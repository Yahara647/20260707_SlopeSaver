import tkinter as tk
from tkinter import messagebox, ttk

from pymodbus.client import ModbusTcpClient


DEFAULT_HOST = "169.254.136.100"
DEFAULT_PORT = 502
DEFAULT_TIMEOUT = 1.0
OUTPUT_COUNT = 64


class DioTestGui:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title("DIO 動作テスト")
        self.root.resizable(False, False)

        self.host = tk.StringVar(value=DEFAULT_HOST)
        self.output_number = tk.StringVar(value="0")
        self.status = tk.StringVar(value=f"DIO番号 (0～{OUTPUT_COUNT - 1}) を入力してください。")

        frame = ttk.Frame(root, padding=12)
        frame.grid()

        ttk.Label(frame, text="接続先 IP").grid(row=0, column=0, sticky="w", pady=4)
        ttk.Entry(frame, textvariable=self.host, width=24).grid(
            row=0, column=1, padx=(8, 0), pady=4
        )

        ttk.Label(frame, text=f"DIO番号 (0～{OUTPUT_COUNT - 1})").grid(
            row=1, column=0, sticky="w", pady=4
        )
        ttk.Entry(frame, textvariable=self.output_number, width=24).grid(
            row=1, column=1, padx=(8, 0), pady=4
        )

        self.on_button = ttk.Button(
            frame, text="指定したDIOをON", command=lambda: self.set_output(True)
        )
        self.on_button.grid(row=2, column=0, sticky="ew", padx=(0, 4), pady=(8, 4))

        self.off_button = ttk.Button(
            frame, text="指定したDIOをOFF", command=lambda: self.set_output(False)
        )
        self.off_button.grid(row=2, column=1, sticky="ew", padx=(4, 0), pady=(8, 4))

        self.all_on_button = ttk.Button(
            frame,
            text=f"0～{OUTPUT_COUNT - 1}をすべてON",
            command=lambda: self.set_all_outputs(True),
        )
        self.all_on_button.grid(row=3, column=0, sticky="ew", padx=(0, 4), pady=4)

        self.all_off_button = ttk.Button(
            frame,
            text=f"0～{OUTPUT_COUNT - 1}をすべてOFF",
            command=lambda: self.set_all_outputs(False),
        )
        self.all_off_button.grid(row=3, column=1, sticky="ew", padx=(4, 0), pady=4)

        ttk.Label(frame, textvariable=self.status, wraplength=300).grid(
            row=4, column=0, columnspan=2, sticky="w", pady=(4, 0)
        )

    def set_output(self, state: bool) -> None:
        host = self.host.get().strip()
        try:
            address = int(self.output_number.get())
        except ValueError:
            messagebox.showerror("入力エラー", "DIO番号は整数で入力してください。")
            return

        if not host:
            messagebox.showerror("入力エラー", "接続先 IP を入力してください。")
            return
        if not 0 <= address < OUTPUT_COUNT:
            messagebox.showerror(
                "入力エラー", f"DIO番号は 0～{OUTPUT_COUNT - 1} で指定してください。"
            )
            return

        buttons = (self.on_button, self.off_button, self.all_on_button, self.all_off_button)
        for button in buttons:
            button.configure(state="disabled")
        state_label = "ON" if state else "OFF"
        try:
            client = ModbusTcpClient(host, port=DEFAULT_PORT, timeout=DEFAULT_TIMEOUT)
            try:
                if not client.connect():
                    raise ConnectionError(f"{host}:{DEFAULT_PORT} に接続できませんでした。")

                response = client.write_coil(address, state)
                if response is None or response.isError():
                    raise RuntimeError(f"DIO {address} の書き込みに失敗しました。")
            finally:
                client.close()
        except Exception as error:
            self.status.set(f"エラー: {error}")
            messagebox.showerror("DIO 操作エラー", str(error))
        else:
            self.status.set(f"DIO {address} を {state_label} にしました。")
        finally:
            for button in buttons:
                button.configure(state="normal")

    def set_all_outputs(self, state: bool) -> None:
        host = self.host.get().strip()
        if not host:
            messagebox.showerror("入力エラー", "接続先 IP を入力してください。")
            return

        buttons = (self.on_button, self.off_button, self.all_on_button, self.all_off_button)
        for button in buttons:
            button.configure(state="disabled")

        state_label = "ON" if state else "OFF"
        try:
            client = ModbusTcpClient(host, port=DEFAULT_PORT, timeout=DEFAULT_TIMEOUT)
            try:
                if not client.connect():
                    raise ConnectionError(
                        f"{host}:{DEFAULT_PORT} に接続できませんでした。"
                    )

                response = client.write_coils(0, [state] * OUTPUT_COUNT)
                if response is None or response.isError():
                    raise RuntimeError(
                        f"DIO 0～{OUTPUT_COUNT - 1} の書き込みに失敗しました。"
                    )
            finally:
                client.close()
        except Exception as error:
            self.status.set(f"エラー: {error}")
            messagebox.showerror("DIO 操作エラー", str(error))
        else:
            self.status.set(
                f"DIO 0～{OUTPUT_COUNT - 1} をすべて {state_label} にしました。"
            )
        finally:
            for button in buttons:
                button.configure(state="normal")


def main() -> None:
    root = tk.Tk()
    DioTestGui(root)
    root.mainloop()


if __name__ == "__main__":
    main()
