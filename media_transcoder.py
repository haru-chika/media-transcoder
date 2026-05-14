import tkinter as tk
from tkinter import filedialog, messagebox
import subprocess
import os
import threading
from pathlib import Path
from typing import List, Callable, Optional

# --- Constants ---
MEDIA_EXTENSIONS = [
    ".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm",
    ".mp3", ".wav", ".aac", ".flac", ".ogg", ".m4a", ".wma",
]

OUTPUT_FORMATS = [".mp3", ".m4a (AAC)", ".m4a (ALAC)", ".flac", ".wav"]

BITRATE_SETTINGS = {
    "オリジナル維持": "original",
    "高音質 (320kbps)": "320k",
    "標準 (192kbps)": "192k",
    "軽量 (128kbps)": "128k"
}

# --- Core Logic ---
class TranscoderCore:
    def __init__(self, log_callback: Callable[[str], None]):
        self.log_message = log_callback

    def is_media_file(self, file_path: Path) -> bool:
        return file_path.suffix.lower() in MEDIA_EXTENSIONS

    def get_files_to_convert(self, input_path: Path) -> List[Path]:
        files = []
        if input_path.is_file():
            if self.is_media_file(input_path):
                files.append(input_path)
        elif input_path.is_dir():
            for item in input_path.iterdir():
                if item.is_file() and self.is_media_file(item):
                    files.append(item)
        return files

    def convert_files(self, files: List[Path], output_dir: Path, output_format: str, bitrate_setting: str, embed_art: bool, on_complete: Callable[[List[Path]], None]):
        self.log_message("--- 変換開始 ---")
        self.log_message(f"出力先フォルダ: {output_dir}")
        self.log_message(f"出力形式: {output_format}")
        self.log_message(f"ビットレート: {bitrate_setting}")
        self.log_message(f"アルバムアート埋め込み: {embed_art}")
        self.log_message(f"{len(files)} 個のファイルを変換します。")

        failed_files = []
        for i, input_file in enumerate(files):
            self.log_message(f"[{i+1}/{len(files)}] 処理中: {input_file.name}")
            try:
                self._convert_single_file(input_file, output_dir, output_format, bitrate_setting, embed_art)
            except FileNotFoundError:
                self.log_message(f"エラー発生: FFmpegが見つかりません。FFmpegがインストールされ、システムに認識されているか確認してください。")
                failed_files.append(input_file)
            except Exception as e:
                self.log_message(f"エラー発生: {input_file.name} - {e}")
                failed_files.append(input_file)

        self.log_message("--- 全ての変換処理が完了しました ---")
        on_complete(failed_files)

    def _convert_single_file(self, input_file: Path, output_dir: Path, output_format: str, bitrate_setting: str, embed_art: bool):
        base_name = input_file.stem
        
        # 実際の拡張子を決定
        if output_format.startswith(".m4a"):
            actual_ext = ".m4a"
        else:
            actual_ext = output_format
            
        output_filename = f"{base_name}{actual_ext}"
        output_file_path = output_dir / output_filename

        # 同名ファイルが存在する場合のリネーム処理
        counter = 1
        while output_file_path.exists():
            output_filename = f"{base_name}_{counter}{actual_ext}"
            output_file_path = output_dir / output_filename
            counter += 1

        is_video_input = input_file.suffix.lower() in [".mp4", ".mkv", ".avi", ".mov"]
        is_audio_output_with_art = output_format in [".mp3", ".m4a (AAC)", ".m4a (ALAC)"]

        input_args = ["ffmpeg", "-y", "-i", str(input_file)]
        temp_image_path = None
        
        if embed_art and is_video_input and is_audio_output_with_art:
            temp_image_path = output_dir / f"{base_name}_temp_art.jpg"
            extract_art_command = ["ffmpeg", "-y", "-i", str(input_file), "-vframes", "1", str(temp_image_path)]
            self.log_message(f"アルバムアート抽出: {' '.join(extract_art_command)}")
            subprocess.run(extract_art_command, check=True, capture_output=True, text=True, encoding="utf-8", errors="replace")
            
            # 第2の入力としてアルバムアートを追加
            input_args.extend(["-i", str(temp_image_path)])

        output_args = []

        # マッピング設定
        if embed_art and is_video_input and is_audio_output_with_art:
            output_args.extend(["-map", "0:a", "-map", "1:v", "-c:v", "mjpeg", "-disposition:v", "attached_pic"])
        elif is_video_input and is_audio_output_with_art and not embed_art:
            output_args.extend(["-map", "0:a"])

        # 出力フォーマットとエンコーダの設定
        if output_format == ".mp3":
            output_args.extend(["-c:a", "libmp3lame"])
            if bitrate_setting == "original":
                output_args.extend(["-q:a", "0"]) # VBR最高品質
            else:
                output_args.extend(["-b:a", bitrate_setting])
                
        elif output_format == ".m4a (AAC)":
            output_args.extend(["-c:a", "aac"])
            if bitrate_setting == "original":
                output_args.extend(["-q:a", "2"]) # AACのVBR品質
            else:
                output_args.extend(["-b:a", bitrate_setting])
            output_args.extend(["-movflags", "+faststart"])
            
        elif output_format == ".m4a (ALAC)":
            output_args.extend(["-c:a", "alac"])
            
        elif output_format == ".flac":
            output_args.extend(["-c:a", "flac"])
            
        elif output_format == ".wav":
            output_args.extend(["-c:a", "pcm_s16le"])

        # 全ての引数を結合
        ffmpeg_command = input_args + output_args + [str(output_file_path)]

        self.log_message(f"FFmpegコマンド: {' '.join(ffmpeg_command)}")
        
        try:
            process = subprocess.run(ffmpeg_command, check=True, capture_output=True, text=True, encoding="utf-8", errors="replace")
            # ログに絶対パスを表示
            self.log_message(f"成功: {output_file_path.absolute()}")
        except subprocess.CalledProcessError as e:
            self.log_message(f"FFmpegエラー:\n{e.stderr}")
            raise e
        finally:
            if temp_image_path and temp_image_path.exists():
                try:
                    os.remove(temp_image_path)
                    self.log_message(f"一時ファイルを削除しました。")
                except OSError as e:
                    self.log_message(f"一時ファイルの削除に失敗しました: {e}")

# --- UI Application ---
class MediaTranscoderApp:
    def __init__(self, master):
        self.master = master
        master.title("Media Transcoder")

        # Core logic instatiation
        self.core = TranscoderCore(log_callback=self.log_message)

        # Variables
        self.input_path = tk.StringVar()
        self.output_path = tk.StringVar()
        self.output_format = tk.StringVar(value=OUTPUT_FORMATS[0])
        self.bitrate_setting = tk.StringVar(value="original")
        self.embed_album_art = tk.BooleanVar(value=False)

        self.create_widgets()

    def create_widgets(self):
        # 1. Path Selection
        path_frame = tk.LabelFrame(self.master, text="パス選択")
        path_frame.pack(pady=10, padx=10, fill="x")

        tk.Label(path_frame, text="入力元:").grid(row=0, column=0, padx=5, pady=5)
        tk.Entry(path_frame, textvariable=self.input_path, width=50).grid(row=0, column=1, padx=5, pady=5)
        tk.Button(path_frame, text="参照 (ファイル/フォルダ)", command=self.ask_input_type).grid(row=0, column=2, padx=5, pady=5)

        tk.Label(path_frame, text="出力先:").grid(row=1, column=0, padx=5, pady=5)
        tk.Entry(path_frame, textvariable=self.output_path, width=50).grid(row=1, column=1, padx=5, pady=5)
        tk.Button(path_frame, text="参照 (フォルダ)", command=self.select_output_path).grid(row=1, column=2, padx=5, pady=5)

        # 2. Output Format Setting
        format_frame = tk.LabelFrame(self.master, text="出力フォーマット設定")
        format_frame.pack(pady=10, padx=10, fill="x")

        for i, fmt in enumerate(OUTPUT_FORMATS):
            tk.Radiobutton(format_frame, text=fmt, variable=self.output_format, value=fmt).grid(row=0, column=i, padx=5, pady=5)

        # 3. Quality/Bitrate Setting
        bitrate_frame = tk.LabelFrame(self.master, text="音質/ビットレート設定")
        bitrate_frame.pack(pady=10, padx=10, fill="x")

        for i, (text, value) in enumerate(BITRATE_SETTINGS.items()):
            tk.Radiobutton(bitrate_frame, text=text, variable=self.bitrate_setting, value=value).grid(row=0, column=i, padx=5, pady=5)

        # 4. Option Setting
        option_frame = tk.LabelFrame(self.master, text="オプション設定")
        option_frame.pack(pady=10, padx=10, fill="x")

        tk.Checkbutton(option_frame, text="動画の1フレーム目をアルバムアートとして埋め込む", variable=self.embed_album_art).pack(anchor="w", padx=5, pady=5)

        # 5. Execute/Log Area
        execute_log_frame = tk.LabelFrame(self.master, text="実行・ログ")
        execute_log_frame.pack(pady=10, padx=10, fill="both", expand=True)

        self.start_button = tk.Button(execute_log_frame, text="変換開始", command=self.start_conversion_thread)
        self.start_button.pack(pady=5)

        self.log_text = tk.Text(execute_log_frame, height=12, state="disabled")
        self.log_text.pack(pady=5, padx=5, fill="both", expand=True)

    def log_message(self, message: str):
        self.master.after(0, self._log_message_safe, message)

    def _log_message_safe(self, message: str):
        self.log_text.config(state="normal")
        self.log_text.insert(tk.END, message + "\n")
        self.log_text.see(tk.END)
        self.log_text.config(state="disabled")

    def ask_input_type(self):
        dialog = tk.Toplevel(self.master)
        dialog.title("入力元選択")
        dialog.transient(self.master)
        dialog.grab_set()

        tk.Label(dialog, text="入力元の種類を選択してください:").pack(pady=10, padx=20)

        tk.Button(dialog, text="単一ファイル", command=lambda: self._select_file(dialog), width=20).pack(pady=5)
        tk.Button(dialog, text="フォルダ一括", command=lambda: self._select_folder(dialog), width=20).pack(pady=5)
        tk.Button(dialog, text="キャンセル", command=dialog.destroy, width=20).pack(pady=5)

    def _select_file(self, dialog):
        path = filedialog.askopenfilename()
        if path:
            self.input_path.set(path)
            self.log_message(f"入力元ファイルを選択: {path}")
        dialog.destroy()

    def _select_folder(self, dialog):
        path = filedialog.askdirectory()
        if path:
            self.input_path.set(path)
            self.log_message(f"入力元フォルダを選択: {path}")
        dialog.destroy()

    def select_output_path(self):
        path = filedialog.askdirectory()
        if path:
            self.output_path.set(path)
            self.log_message(f"出力先フォルダを選択: {path}")

    def start_conversion_thread(self):
        threading.Thread(target=self.start_conversion, daemon=True).start()

    def start_conversion(self):
        input_path_str = self.input_path.get()
        output_path_str = self.output_path.get()

        if not input_path_str or not output_path_str:
            messagebox.showerror("エラー", "入力元と出力先を指定してください。")
            return

        self.master.after(0, lambda: self.start_button.config(state="disabled"))

        input_path = Path(input_path_str)
        output_dir = Path(output_path_str)
        
        files_to_convert = self.core.get_files_to_convert(input_path)

        if not files_to_convert:
            self.master.after(0, lambda: messagebox.showerror("エラー", "有効なメディアファイルが見つかりませんでした。"))
            self.log_message("--- 変換中断 ---")
            self.master.after(0, lambda: self.start_button.config(state="normal"))
            return

        # 変換ロジックの呼び出し
        self.core.convert_files(
            files=files_to_convert,
            output_dir=output_dir,
            output_format=self.output_format.get(),
            bitrate_setting=self.bitrate_setting.get(),
            embed_art=self.embed_album_art.get(),
            on_complete=lambda failed: self.on_conversion_complete(output_dir, failed)
        )

    def on_conversion_complete(self, output_dir: Path, failed_files: List[Path]):
        if failed_files:
            self.master.after(0, lambda: messagebox.showerror("完了（エラーあり）", f"{len(failed_files)}個のファイルの変換に失敗しました。\nFFmpegがインストールされているか等、詳細はログをご確認ください。"))
        else:
            self.master.after(0, lambda: messagebox.showinfo("完了", "全ての変換処理が完了しました。"))
        
        self.master.after(0, lambda: self.start_button.config(state="normal"))
        
        # Windowsで出力先フォルダを自動で開く
        try:
            os.startfile(str(output_dir))
        except Exception as e:
            self.log_message(f"フォルダを開けませんでした: {e}")


if __name__ == "__main__":
    root = tk.Tk()
    app = MediaTranscoderApp(root)
    root.mainloop()