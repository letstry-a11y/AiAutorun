"""
SyncGood 自动化任务循环器（Claude CLI 版）
让 Claude 持续从任务队列中取任务并自主完成。
通过 `claude -p` 命令调用 Claude Code，Claude 自带文件读写、命令执行等全部能力。

使用方法：
    1. 确保已安装 Claude Code CLI（claude 命令可用）
    2. 在 tasks.json 中添加任务
    3. python task_runner.py
"""

import json
import os
import subprocess
import sys
import time
from datetime import datetime

# ============================================================
# 配置
# ============================================================
TASKS_FILE = "tasks.json"
LOG_DIR = "logs"
WORK_DIR = os.path.dirname(os.path.abspath(__file__))
CLAUDE_CMD = "claude"               # Claude CLI 命令
MAX_TASK_TIMEOUT = 1800             # 单个任务最大超时（秒）= 30 分钟
PAUSE_BETWEEN_TASKS = 3            # 任务间隔（秒）


# ============================================================
# 任务队列管理
# ============================================================

def load_tasks() -> list:
    tasks_path = os.path.join(WORK_DIR, TASKS_FILE)
    if not os.path.exists(tasks_path):
        print(f"  [!] 任务文件不存在: {tasks_path}")
        return []
    with open(tasks_path, "r", encoding="utf-8") as f:
        return json.load(f)


def save_tasks(tasks: list):
    tasks_path = os.path.join(WORK_DIR, TASKS_FILE)
    with open(tasks_path, "w", encoding="utf-8") as f:
        json.dump(tasks, f, ensure_ascii=False, indent=2)


def get_next_task(tasks: list) -> dict | None:
    for task in tasks:
        if task["status"] == "pending":
            return task
    return None


# ============================================================
# 日志
# ============================================================

def setup_logging() -> str:
    log_dir = os.path.join(WORK_DIR, LOG_DIR)
    os.makedirs(log_dir, exist_ok=True)
    return log_dir


def save_log(log_dir: str, task: dict, output: str):
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_title = "".join(c if c.isalnum() or c in "._-" else "_" for c in task["title"])
    log_file = os.path.join(log_dir, f"task_{task['id']}_{safe_title}_{timestamp}.txt")
    with open(log_file, "w", encoding="utf-8") as f:
        f.write(f"=== Task #{task['id']}: {task['title']} ===\n")
        f.write(f"Time: {timestamp}\n")
        f.write(f"Prompt:\n{task['prompt']}\n")
        f.write(f"\n{'=' * 60}\n\n")
        f.write(output)
    print(f"  [LOG] 日志已保存: {log_file}")


# ============================================================
# 核心：调用 Claude CLI
# ============================================================

def run_claude_task(task: dict) -> tuple[bool, str]:
    """
    通过 claude -p 调用 Claude Code 来处理一个任务。
    返回 (成功与否, 输出内容)。
    """
    prompt = (
        f"你正在开发 SyncGood 文件同步项目。请完成以下任务：\n\n"
        f"**{task['title']}**\n\n"
        f"{task['prompt']}\n\n"
        f"请先阅读 docs/python_file_sync_SRS.md 了解项目需求，"
        f"然后查看已有代码结构，最后完成任务。写出高质量、可运行的代码。"
    )

    cmd = [
        CLAUDE_CMD,
        "-p", prompt,
        "--output-format", "stream-json",
        "--verbose",
        "--dangerously-skip-permissions"
    ]

    print(f"  [CLI] 正在调用 Claude Code...")
    print(f"  [CLI] 命令: claude -p ... --output-format stream-json --verbose --dangerously-skip-permissions")

    try:
        # 清除 CLAUDECODE 环境变量，避免"嵌套会话"检测
        env = os.environ.copy()
        env.pop("CLAUDECODE", None)

        # 使用 Popen 实时流式输出
        process = subprocess.Popen(
            cmd,
            cwd=WORK_DIR,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            bufsize=1
        )

        output_lines = []
        result_text = ""
        current_tool = ""
        tool_input_json = ""
        start = time.time()
        turn_count = 0
        total_input_tokens = 0
        total_output_tokens = 0

        for raw_line in process.stdout:
            raw_line = raw_line.rstrip("\n")
            if not raw_line:
                continue

            # 解析 stream-json 格式
            try:
                event = json.loads(raw_line)
                etype = event.get("type", "")

                if etype == "assistant" and "message" in event:
                    turn_count += 1
                    # 提取本轮 token 用量
                    usage = event.get("message", {}).get("usage", {})
                    input_tok = usage.get("input_tokens", 0)
                    output_tok = usage.get("output_tokens", 0)
                    total_input_tokens += input_tok
                    total_output_tokens += output_tok
                    tok_info = ""
                    if input_tok or output_tok:
                        tok_info = f"  (input: {input_tok:,} / output: {output_tok:,} tokens)"
                    print(f"\n  ── 第 {turn_count} 轮 ──{tok_info}", flush=True)

                elif etype == "content_block_start":
                    cb = event.get("content_block", {})
                    if cb.get("type") == "tool_use":
                        current_tool = cb.get("name", "?")
                        tool_input_json = ""
                    elif cb.get("type") == "text":
                        current_tool = ""

                elif etype == "content_block_delta":
                    delta = event.get("delta", {})
                    dtype = delta.get("type", "")

                    if dtype == "text_delta":
                        text = delta.get("text", "")
                        print(text, end="", flush=True)
                        result_text += text

                    elif dtype == "input_json_delta":
                        # 收集工具输入的 JSON 片段
                        tool_input_json += delta.get("partial_json", "")

                elif etype == "content_block_stop":
                    # 工具调用结束，解析并显示工具信息
                    if current_tool and tool_input_json:
                        try:
                            tool_input = json.loads(tool_input_json)
                            if current_tool in ("Read", "read_file"):
                                print(f"  [READ]  {tool_input.get('file_path', tool_input.get('path', '?'))}", flush=True)
                            elif current_tool in ("Write", "write_file"):
                                fp = tool_input.get('file_path', tool_input.get('path', '?'))
                                content = tool_input.get('content', '')
                                print(f"  [WRITE] {fp} ({len(content)} 字符)", flush=True)
                            elif current_tool in ("Edit",):
                                fp = tool_input.get('file_path', '?')
                                print(f"  [EDIT]  {fp}", flush=True)
                            elif current_tool in ("Bash", "run_command"):
                                cmd_str = tool_input.get('command', '')
                                print(f"  [BASH]  {cmd_str[:120]}", flush=True)
                            elif current_tool in ("Glob",):
                                print(f"  [GLOB]  {tool_input.get('pattern', '?')}", flush=True)
                            elif current_tool in ("Grep",):
                                print(f"  [GREP]  {tool_input.get('pattern', '?')}", flush=True)
                            else:
                                print(f"  [TOOL]  {current_tool}", flush=True)
                        except json.JSONDecodeError:
                            print(f"  [TOOL]  {current_tool}", flush=True)
                        current_tool = ""
                        tool_input_json = ""

                elif etype == "result":
                    result_text = event.get("result", result_text)
                    cost = event.get("cost_usd", 0)
                    duration = event.get("duration_ms", 0)
                    turns = event.get("num_turns", turn_count)
                    # 从 result 事件中也尝试获取 token 统计
                    usage = event.get("usage", {})
                    if usage:
                        total_input_tokens = usage.get("input_tokens", total_input_tokens)
                        total_output_tokens = usage.get("output_tokens", total_output_tokens)
                    total_tokens = total_input_tokens + total_output_tokens
                    print(f"\n  {'=' * 50}", flush=True)
                    print(f"  [DONE] 完成!", flush=True)
                    print(f"    轮数:     {turns}", flush=True)
                    print(f"    Tokens:   {total_tokens:,} (input: {total_input_tokens:,} / output: {total_output_tokens:,})", flush=True)
                    print(f"    费用:     ${cost:.4f}", flush=True)
                    print(f"    耗时:     {duration/1000:.1f}s", flush=True)

            except json.JSONDecodeError:
                print(f"    {raw_line}", flush=True)

            output_lines.append(raw_line)

            # 超时检查
            if time.time() - start > MAX_TASK_TIMEOUT:
                process.kill()
                msg = f"[TIMEOUT] 任务超时 ({MAX_TASK_TIMEOUT}s)"
                print(f"\n  {msg}")
                return False, result_text + f"\n{msg}"

        process.wait()
        success = process.returncode == 0

        return success, result_text or "\n".join(output_lines)

    except FileNotFoundError:
        msg = (
            "[ERROR] 找不到 claude 命令！\n"
            "请确保已安装 Claude Code CLI：\n"
            "  npm install -g @anthropic-ai/claude-code"
        )
        print(f"  {msg}")
        return False, msg

    except Exception as e:
        msg = f"[ERROR] 执行失败: {e}"
        print(f"  {msg}")
        return False, msg


# ============================================================
# 主循环
# ============================================================

def main():
    print("=" * 60)
    print("  SyncGood 自动化任务循环器 (Claude CLI)")
    print("  按 Ctrl+C 随时安全退出")
    print("=" * 60)

    # 检查 claude 命令是否可用
    try:
        ver = subprocess.run(
            [CLAUDE_CMD, "--version"],
            capture_output=True, text=True, timeout=10
        )
        print(f"\n[OK] Claude CLI: {ver.stdout.strip()}")
    except (FileNotFoundError, subprocess.TimeoutExpired):
        print("\n[ERROR] 找不到 claude 命令！")
        print("请先安装: npm install -g @anthropic-ai/claude-code")
        sys.exit(1)

    log_dir = setup_logging()

    print(f"[CONFIG] 任务文件: {TASKS_FILE}")
    print(f"[CONFIG] 工作目录: {WORK_DIR}")
    print(f"[CONFIG] 日志目录: {log_dir}")
    print(f"[CONFIG] 单任务超时: {MAX_TASK_TIMEOUT}s")

    completed_count = 0

    while True:
        tasks = load_tasks()
        if not tasks:
            print("\n[!] 任务文件为空，等待任务...")
            time.sleep(5)
            continue

        task = get_next_task(tasks)
        if not task:
            done = sum(1 for t in tasks if t["status"] == "done")
            failed = sum(1 for t in tasks if t["status"] == "failed")
            print(f"\n[INFO] 所有任务处理完毕！(完成: {done}, 失败: {failed})")
            print("[INFO] 等待新任务...（编辑 tasks.json 添加新任务后自动继续）")
            time.sleep(10)
            continue

        # ─── 开始处理任务 ───
        print(f"\n{'─' * 60}")
        print(f"  TASK #{task['id']}: {task['title']}")
        print(f"{'─' * 60}")

        task["status"] = "running"
        task["started_at"] = datetime.now().isoformat()
        save_tasks(tasks)

        try:
            start_time = time.time()
            success, output = run_claude_task(task)
            elapsed = time.time() - start_time

            task["status"] = "done" if success else "failed"
            task["result"] = output[:2000]  # 保存前 2000 字符
            task["completed_at"] = datetime.now().isoformat()
            task["elapsed_seconds"] = round(elapsed, 1)
            save_tasks(tasks)

            save_log(log_dir, task, output)

            if success:
                completed_count += 1
                print(f"\n  [OK] 任务 #{task['id']} 完成！耗时 {elapsed:.1f}s")
            else:
                print(f"\n  [FAIL] 任务 #{task['id']} 失败，耗时 {elapsed:.1f}s")

            print(f"  [STATS] 累计完成: {completed_count}")

        except KeyboardInterrupt:
            print("\n\n  [!] 用户中断，正在保存状态...")
            task["status"] = "pending"
            save_tasks(tasks)
            print("  [!] 任务状态已恢复为 pending，安全退出。")
            sys.exit(0)

        except Exception as e:
            print(f"\n  [ERROR] 意外错误: {e}")
            task["status"] = "failed"
            task["result"] = str(e)
            save_tasks(tasks)

        # 任务间暂停
        print(f"\n  [...] {PAUSE_BETWEEN_TASKS}s 后开始下一个任务...")
        time.sleep(PAUSE_BETWEEN_TASKS)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\n[!] 已安全退出。")
