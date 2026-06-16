"""Company Research - FastAPI 服务器入口"""
import sys
import os
import uuid
import json
import asyncio
import argparse

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import StreamingResponse, FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from preflight import run_all_checks, CheckLevel
from generator import generate_reports

app = FastAPI(title="Company Research", version="1.0.0")

STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static')

# 并发控制
_active_jobs: dict = {}
MAX_CONCURRENT = 2


def _parse_args():
    parser = argparse.ArgumentParser(description='Company Research Server')
    parser.add_argument('--skip-check', action='store_true', help='跳过环境检测')
    parser.add_argument('--check-only', action='store_true', help='只检测不启动')
    parser.add_argument('--port', type=int, default=0, help='指定端口 (0=自动)')
    return parser.parse_args()


# ---- 路由 ----

@app.get("/", response_class=HTMLResponse)
async def index():
    """返回 Web UI"""
    html_path = os.path.join(STATIC_DIR, 'index.html')
    if not os.path.exists(html_path):
        raise HTTPException(status_code=503, detail="Web UI not found. Please check static/index.html exists.")
    with open(html_path, 'r', encoding='utf-8') as f:
        return HTMLResponse(f.read())


@app.get("/api/preflight")
async def preflight():
    """执行环境检测并返回结果"""
    results = run_all_checks()
    return JSONResponse([
        {
            'name': r.name,
            'level': r.level.value,
            'ok': r.ok,
            'detail': r.detail,
            'fix': r.fix,
        } for r in results
    ])


@app.post("/api/generate")
async def generate(request: Request):
    """启动报告生成"""
    if len(_active_jobs) >= MAX_CONCURRENT:
        raise HTTPException(status_code=429, detail="并发任务过多，请等待当前任务完成后再试")

    body = await request.json()
    company = body.get('company', '').strip()

    # 输入校验
    if not company:
        raise HTTPException(status_code=400, detail="公司名称不能为空")
    if len(company) > 200:
        raise HTTPException(status_code=400, detail="公司名称过长")
    forbidden = [';', '|', '&', '$', '`', '(', ')', '{', '}', '<', '>', '\n', '\r']
    for ch in forbidden:
        if ch in company:
            raise HTTPException(status_code=400, detail=f"公司名称包含非法字符: {ch}")

    session_id = uuid.uuid4().hex[:12]
    _active_jobs[session_id] = {'status': 'running', 'company': company}

    return JSONResponse({'session_id': session_id})


@app.get("/api/generate/{session_id}/stream")
async def stream_progress(session_id: str, request: Request):
    """SSE 端点：实时推送报告生成进度"""
    if session_id not in _active_jobs:
        raise HTTPException(status_code=404, detail="无效的 session_id")

    job = _active_jobs[session_id]
    company = job['company']

    async def event_stream():
        queue = asyncio.Queue()

        async def progress_callback(step: str, message: str, progress: int):
            await queue.put({'step': step, 'message': message, 'progress': progress})

        try:
            # 先发初始事件
            yield f"data: {json.dumps({'step': 'start', 'message': f'开始调研: {company}', 'progress': 0}, ensure_ascii=False)}\n\n"

            # 启动生成（20 分钟超时）
            result = await asyncio.wait_for(
                generate_reports(company, session_id, progress_callback),
                timeout=1200
            )

            # 推送成功完成
            files = []
            if result['company_overview']:
                files.append({
                    'label': '公司概况 (.docx)',
                    'filename': os.path.basename(result['company_overview']['docx']),
                    'type': 'docx'
                })
                files.append({
                    'label': '公司概况 (.md)',
                    'filename': os.path.basename(result['company_overview']['md']),
                    'type': 'md'
                })
            if result['industry_report']:
                files.append({
                    'label': '行业报告 (.docx)',
                    'filename': os.path.basename(result['industry_report']['docx']),
                    'type': 'docx'
                })
                files.append({
                    'label': '行业报告 (.md)',
                    'filename': os.path.basename(result['industry_report']['md']),
                    'type': 'md'
                })

            done_msg = json.dumps({
                'step': 'done', 'progress': 100,
                'message': '报告生成完成',
                'files': files,
                'errors': result.get('errors', []),
            }, ensure_ascii=False)
            yield f"data: {done_msg}\n\n"

        except asyncio.TimeoutError:
            err = json.dumps({'step': 'error', 'message': '生成超时，请尝试缩短公司名或检查网络后重试'}, ensure_ascii=False)
            yield f"data: {err}\n\n"
        except Exception as e:
            err = json.dumps({'step': 'error', 'message': f'生成失败: {str(e)}'}, ensure_ascii=False)
            yield f"data: {err}\n\n"
        finally:
            _active_jobs.pop(session_id, None)

    return StreamingResponse(
        event_stream(),
        media_type='text/event-stream',
        headers={
            'Cache-Control': 'no-cache',
            'Connection': 'keep-alive',
            'X-Accel-Buffering': 'no',
        }
    )


@app.get("/api/download/{filename}")
async def download(filename: str):
    """下载生成的文件"""
    output_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'output')
    file_path = os.path.normpath(os.path.join(output_dir, filename))
    # 白名单路径检查
    if not file_path.startswith(os.path.normpath(output_dir)):
        raise HTTPException(status_code=403, detail="禁止访问")

    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="文件不存在")

    return FileResponse(file_path, filename=filename)


# Mount static files (after routes to avoid shadowing)
if os.path.exists(STATIC_DIR):
    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


# ---- 启动逻辑 ----

def _find_available_port(start: int = 8080) -> int:
    import socket
    port = start
    while port < start + 100:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            if s.connect_ex(('127.0.0.1', port)) != 0:
                return port
        port += 1
    return start


def main():
    args = _parse_args()

    # 检测模式
    has_blocker = False
    if not args.skip_check:
        print("=" * 50)
        print("  Company Research - preflight checks")
        print("=" * 50)
        results = run_all_checks()
        for r in results:
            icon = {'pass': '[OK]', 'info': '[INFO]', 'warn': '[WARN]', 'block': '[BLOCKED]'}[r.level.value]
            print(f"  {icon} {r.name}: {r.detail}")
            if r.fix:
                print(f"       Fix: {r.fix}")
            if r.level == CheckLevel.BLOCK:
                has_blocker = True

        if has_blocker:
            print("\n  Some checks failed. Fix them or use --skip-check to bypass.")
            if args.check_only:
                sys.exit(1)
        else:
            print("\n  All preflight checks passed!")

    if args.check_only:
        sys.exit(0 if not has_blocker else 1)

    # 确定端口
    if args.port > 0:
        port = args.port
    else:
        port = _find_available_port()

    print(f"\n  Starting server: http://localhost:{port}")
    print("  Press Ctrl+C to stop\n")

    import uvicorn
    uvicorn.run(app, host='127.0.0.1', port=port, log_level='info')


if __name__ == '__main__':
    main()
