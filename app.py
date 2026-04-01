import tkinter as tk
from tkinter import filedialog, messagebox
import os
from csv_to_gdt import main as convert_main


class App:
    def __init__(self, root):
        self.root = root
        root.title("CSV → GDT Converter")
        root.geometry("500x300")

        self.csv_path = tk.StringVar()
        self.gdt_path = tk.StringVar()

        tk.Label(root, text="CSV file").pack()
        tk.Entry(root, textvariable=self.csv_path, width=45).pack()

        tk.Button(root, text="Select CSV",
                  command=self.select_csv).pack(pady=4)

        tk.Label(root, text="Output GDT").pack()
        tk.Entry(root, textvariable=self.gdt_path, width=45).pack()

        tk.Button(root, text="Output file",
                  command=self.select_output).pack(pady=4)

        tk.Button(root, text="Convert",
                  command=self.convert).pack(pady=8)

    def select_csv(self):
        file = filedialog.askopenfilename(
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")]
        )
        if file:
            self.csv_path.set(file)

            base = os.path.splitext(file)[0] + ".gdt"
            self.gdt_path.set(base)

    def select_output(self):
        file = filedialog.asksaveasfilename(
            defaultextension=".gdt",
            filetypes=[("Gretl data", "*.gdt")]
        )
        if file:
            self.gdt_path.set(file)

    def convert(self):
        csv_file = self.csv_path.get()
        gdt_file = self.gdt_path.get()

        if not csv_file or not gdt_file:
            messagebox.showerror("Error", "Select input and output file")
            return

        try:
            convert_main([csv_file, "-o", gdt_file])
            messagebox.showinfo("Success", "File converted!")
        except Exception as e:
            messagebox.showerror("Error", str(e))


root = tk.Tk()
App(root)
root.mainloop()