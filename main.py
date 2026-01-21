import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
import subprocess
import threading
import os
import re
import time
import datetime


class TdlGuiApp:
    def __init__(self, root):
        self.root = root
        self.root.title("TDL 下载器")
        self.root.geometry("720x850")

        # === 核心变量 ===
        self.process = None
        self.is_monitoring = False  # 是否开启队列监控
        self.processed_history = set()  # 记录本次运行已完成的URL，防止重复下载

        # 路径配置
        base_dir = os.path.dirname(os.path.abspath(__file__))
        self.tdl_exe = os.path.join(base_dir, "tdl", "tdl.exe")

        self.default_proxy = "socks5://localhost:10808"
        self.default_save_path = "H:\\TGdownload"
        self.default_tg_path = os.path.join(os.environ['APPDATA'], 'Telegram Desktop')

        # 界面变量
        self.status_speed = tk.StringVar(value="等待任务...")
        self.status_info = tk.StringVar(value="队列待机中")

        self.create_widgets()
        self.check_env()

    def create_widgets(self):
        style = ttk.Style()
        style.configure("Title.TLabel", font=('微软雅黑', 10, 'bold'), foreground="#333333")
        style.configure("Info.TLabel", font=('Consolas', 9), foreground="#0055aa")
        style.configure("Speed.TLabel", font=('Consolas', 10), foreground="#009900")

        # ==================== 1. 顶部设置 ====================
        top_frame = ttk.Frame(self.root)
        top_frame.pack(fill="x", padx=10, pady=5)

        # 登录区
        login_frame = ttk.LabelFrame(top_frame, text="账户登录", padding=5)
        login_frame.pack(fill="x", pady=5)
        ttk.Label(login_frame, text="TG路径:").pack(side="left")
        self.tg_path_entry = ttk.Entry(login_frame, width=35)
        self.tg_path_entry.insert(0, self.default_tg_path)
        self.tg_path_entry.pack(side="left", padx=5)
        ttk.Button(login_frame, text="一键登录", command=self.run_login_thread, width=8).pack(side="left")

        # 参数区
        config_frame = ttk.LabelFrame(top_frame, text="下载参数", padding=5)
        config_frame.pack(fill="x", pady=5)

        f1 = ttk.Frame(config_frame);
        f1.pack(fill="x", pady=2)
        ttk.Label(f1, text="保存目录:").pack(side="left")
        self.save_entry = ttk.Entry(f1, width=35)
        self.save_entry.insert(0, self.default_save_path)
        self.save_entry.pack(side="left", padx=5)
        ttk.Button(f1, text="选择", command=self.browse_save_folder, width=6).pack(side="left")

        f2 = ttk.Frame(config_frame);
        f2.pack(fill="x", pady=2)
        ttk.Label(f2, text="代理地址:").pack(side="left")
        self.proxy_entry = ttk.Entry(f2, width=25)
        self.proxy_entry.insert(0, self.default_proxy)
        self.proxy_entry.pack(side="left", padx=5)
        ttk.Label(f2, text="线程:").pack(side="left", padx=(10, 0))
        self.thread_entry = ttk.Entry(f2, width=5);
        self.thread_entry.insert(0, "8");
        self.thread_entry.pack(side="left")
        ttk.Label(f2, text="并发:").pack(side="left", padx=(5, 0))
        self.limit_entry = ttk.Entry(f2, width=5);
        self.limit_entry.insert(0, "4");
        self.limit_entry.pack(side="left")

        # ==================== 2. 动态队列输入区 ====================
        input_frame = ttk.LabelFrame(self.root, text="任务队列 (下载中可随时添加/删除链接)", padding=10)
        input_frame.pack(fill="both", padx=10, pady=5)

        # 文本框
        self.url_text = scrolledtext.ScrolledText(input_frame, height=8, font=('Arial', 10))
        self.url_text.pack(fill="both", expand=True)
        self.url_text.bind("<Control-a>", lambda e: self.url_text.tag_add("sel", "1.0", "end"))

        # 配置“已完成”的样式：灰色+删除线
        self.url_text.tag_config("finished", foreground="#888888", background="#f0f0f0")
        self.url_text.tag_config("processing", background="#e6fffa")  # 正在处理的高亮

        # 按钮
        btn_box = ttk.Frame(input_frame)
        btn_box.pack(fill="x", pady=5)
        # 按钮逻辑改变：不再是“一次性开始”，而是“启动守护进程”
        self.run_btn = ttk.Button(btn_box, text="▶ 启动队列守护 (Start Queue)", command=self.toggle_queue_monitor)
        self.run_btn.pack(side="left", fill="x", expand=True, padx=(0, 5))
        self.stop_btn = ttk.Button(btn_box, text="⏹ 停止所有", command=self.force_stop, state="disabled")
        self.stop_btn.pack(side="right", fill="x", expand=True, padx=(5, 0))

        # ==================== 3. 状态监控 ====================
        info_frame = ttk.LabelFrame(self.root, text="实时状态监控", padding=10)
        info_frame.pack(fill="x", padx=10, pady=5)

        f_info = ttk.Frame(info_frame);
        f_info.pack(fill="x", pady=2)
        ttk.Label(f_info, text="系统负载: ", style="Title.TLabel").pack(side="left")
        ttk.Label(f_info, textvariable=self.status_info, style="Info.TLabel").pack(side="left")

        f_speed = ttk.Frame(info_frame);
        f_speed.pack(fill="x", pady=2)
        ttk.Label(f_speed, text="当前进度: ", style="Title.TLabel").pack(side="left")
        ttk.Label(f_speed, textvariable=self.status_speed, style="Speed.TLabel").pack(side="left")

        # ==================== 4. 日志 ====================
        log_frame = ttk.LabelFrame(self.root, text="详细执行日志", padding=5)
        log_frame.pack(fill="both", expand=True, padx=10, pady=5)

        self.log_box = scrolledtext.ScrolledText(log_frame, height=10, state='disabled', font=('Consolas', 9))
        self.log_box.pack(fill="both", expand=True)

    # === 基础工具 ===
    def log(self, message):
        self.log_box.config(state='normal')
        now = datetime.datetime.now().strftime("%H:%M:%S")
        self.log_box.insert(tk.END, f"[{now}] {message}\n")
        self.log_box.see(tk.END)
        self.log_box.config(state='disabled')

    def check_env(self):
        if os.path.exists(self.tdl_exe):
            self.log(f"核心已就绪: {self.tdl_exe}")
        else:
            self.log(f"错误: 未找到 tdl.exe")

    def browse_save_folder(self):
        path = filedialog.askdirectory()
        if path: self.save_entry.delete(0, tk.END); self.save_entry.insert(0, path)

    def clean_ansi(self, text):
        ansi_escape = re.compile(r'\x1B(?:[@-Z\\-_]|\[[0-?]*[ -/]*[@-~])')
        return ansi_escape.sub('', text)

    # === 队列控制核心逻辑 ===
    def toggle_queue_monitor(self):
        if self.is_monitoring:
            return  # 已经在运行了

        self.is_monitoring = True
        self.run_btn.config(state="disabled", text="队列监控中 (可随时添加链接)...")
        self.stop_btn.config(state="normal")
        self.url_text.config(state="normal")  # 确保用户可以编辑

        # 启动后台守护线程
        threading.Thread(target=self.queue_monitor_loop, daemon=True).start()

    def force_stop(self):
        self.is_monitoring = False
        subprocess.run("taskkill /F /IM tdl.exe /T", shell=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.log(">>> 用户强制停止队列 <<<")
        self.status_speed.set("🚫 已停止")
        self.status_info.set("队列已关闭")
        self.run_btn.config(state="normal", text="▶ 启动队列守护 (Start Queue)")
        self.stop_btn.config(state="disabled")

    def queue_monitor_loop(self):
        """
        守护进程：每隔1秒扫描一次文本框
        """
        self.log(">>> 队列守护已启动，开始扫描任务... <<<")

        while self.is_monitoring:
            # 1. 获取文本框所有内容
            # 注意：这里我们每次都重新读取，所以支持用户随时删改
            content = self.url_text.get("1.0", "end")
            lines = content.split('\n')

            found_new_task = False

            for index, line in enumerate(lines):
                if not self.is_monitoring: break

                url = line.strip()
                # 过滤条件：非空，且不在已完成历史中，且不是注释
                if url and url not in self.processed_history:
                    # 发现新任务！
                    found_new_task = True
                    self.log(f"发现新任务 (行 {index + 1}): {url}")

                    # 视觉标记：正在处理
                    self.mark_line_status(index + 1, "processing")

                    # 执行下载 (阻塞直到下载完成)
                    success = self.run_single_download(url)

                    if success:
                        self.processed_history.add(url)
                        self.mark_line_status(index + 1, "finished")  # 标记为完成
                    else:
                        # 如果失败，暂时不加到history，下次循环还会尝试（或者你可以选择跳过）
                        self.log(f"任务失败，稍后重试: {url}")
                        time.sleep(2)  # 失败冷却

                    # 处理完一个任务后，跳出循环，重新扫描一遍文本框
                    # 这样做是为了防止用户在下载期间删除了前面的行，导致行号错乱
                    break

            if not found_new_task:
                self.status_info.set("队列空闲 (等待添加...)")
                self.status_speed.set("---")
                time.sleep(1.5)  # 没任务时歇一会儿，省资源

        self.log(">>> 队列守护已退出 <<<")

    def mark_line_status(self, line_num, tag_name):
        """改变文本框某行的样式"""
        # 先清除该行的所有标签
        start = f"{line_num}.0"
        end = f"{line_num + 1}.0"
        self.url_text.tag_remove("processing", start, end)
        self.url_text.tag_remove("finished", start, end)
        # 添加新标签
        self.url_text.tag_add(tag_name, start, end)

    def run_single_download(self, url):
        """执行单个下载，返回 True/False"""
        cmd = [
            self.tdl_exe, "dl",
            "-u", url,
            "-d", self.save_entry.get(),
            "-t", self.thread_entry.get(),
            "-l", self.limit_entry.get(),
            "--proxy", self.proxy_entry.get(),
            "--continue"
        ]

        try:
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW

            self.process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding='utf-8',
                errors='replace',
                startupinfo=startupinfo,
                bufsize=1
            )

            current_error = False

            while True:
                line = self.process.stdout.readline()
                if not line and self.process.poll() is not None:
                    break
                if line:
                    clean = self.clean_ansi(line).strip()
                    if not clean: continue

                    # 更新蓝色信息 (CPU/Goroutines)
                    if "CPU:" in clean or "Goroutines:" in clean:
                        self.status_info.set(clean)
                        continue

                    # 更新绿色进度 (Progress)
                    if "[#" in clean or "B/s" in clean:
                        if "]" in clean:
                            display = clean.split("]")[-1].strip()
                            if not display: display = clean
                            self.status_speed.set(display)
                        else:
                            self.status_speed.set(clean)
                        continue

                    # 检查错误
                    if "error" in clean.lower() or "fail" in clean.lower():
                        current_error = True
                        self.log(f"[Err] {clean}")

                    # 写入常规日志
                    self.log(clean)

            self.process.wait()

            # 如果是被强制停止的，不算成功
            if not self.is_monitoring: return False

            return (self.process.returncode == 0) and (not current_error)

        except Exception as e:
            self.log(f"执行异常: {e}")
            return False

    def run_login_thread(self):
        def _login():
            cmd = [self.tdl_exe, "login", "-d", self.tg_path_entry.get(), "--proxy", self.proxy_entry.get()]
            self.log("发送登录指令...")
            subprocess.run(cmd, shell=True)
            self.log("登录指令已执行")

        threading.Thread(target=_login, daemon=True).start()


if __name__ == "__main__":
    root = tk.Tk()
    app = TdlGuiApp(root)
    root.mainloop()