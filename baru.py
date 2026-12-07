import os
import json
import math
import struct
from datetime import datetime
import tkinter as tk
from tkinter import messagebox, ttk

#Konfigurasi sistem
DISK_NAME = "disk"
HEADER_SIZE = 131072
DEFAULT_BLOCK_SIZE = 4096
MAX_INODES = 256
PREFIX_SIZE = 16
MAGIC = b"PYVFS001"

#Warna VFS
COLOR_BG_MAIN = "#1e1e2f"      
COLOR_CARD = "#2d2d44"         
COLOR_TEXT = "#ffffff"         
COLOR_BTN_PRIMARY = "#4e73df"  
COLOR_BTN_SUCCESS = "#1cc88a"  
COLOR_BTN_WARNING = "#f6c23e"  
COLOR_BTN_DANGER = "#e74a3b"   


class VFSError(Exception):
    pass


class VirtualFileSystem:
    def __init__(self, disk_path=DISK_NAME):
        self.disk_path = disk_path
        self.meta = None

    def exists(self):
        return os.path.isfile(self.disk_path)

    def _load(self):
        if not self.exists():
            raise VFSError("Disk tidak tersedia. Silakan buat format disk terlebih dahulu.")
        with open(self.disk_path, "rb") as f:
            prefix = f.read(PREFIX_SIZE)
            if len(prefix) < PREFIX_SIZE or prefix[:8] != MAGIC:
                raise VFSError("Format disk rusak.")
            meta_len = struct.unpack(">I", prefix[8:12])[0]
            raw = f.read(meta_len)
            self.meta = json.loads(raw.decode("utf-8"))
        return self.meta

    def _save_meta(self):
        raw = json.dumps(self.meta, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        if len(raw) > HEADER_SIZE - PREFIX_SIZE:
            raise VFSError("Metadata terlalu besar!")
        with open(self.disk_path, "r+b") as f:
            f.seek(0)
            f.write(MAGIC + struct.pack(">I", len(raw)) + b"\x00" * 4)
            f.write(raw)
            f.write(b"\x00" * (HEADER_SIZE - PREFIX_SIZE - len(raw)))

    def format_disk(self, size_mb=10):
        total_size = size_mb * 1024 * 1024
        total_blocks = (total_size - HEADER_SIZE) // DEFAULT_BLOCK_SIZE
        
        self.meta = {
            "version": 1,
            "disk_name": self.disk_path,
            "disk_size": total_size,
            "block_size": DEFAULT_BLOCK_SIZE,
            "total_blocks": total_blocks,
            "free_blocks": list(range(total_blocks)),
            "next_inode": 1,
            "inodes": {
                "0": {
                    "id": 0, "name": "/", "type": "dir", "parent": None, 
                    "size": 0, "blocks": [], "created_at": str(datetime.now().strftime("%Y-%m-%d %H:%M"))
                }
            }
        }
        with open(self.disk_path, "wb") as f:
            f.truncate(total_size)
        self._save_meta()

    def _require(self):
        if self.meta is None:
            self._load()

    def list_dir(self, current_dir_id):
        self._require()
        result = []
        for inode in self.meta["inodes"].values():
            if inode["parent"] == current_dir_id:
                result.append(inode)
        return sorted(result, key=lambda x: (x["type"] != "dir", x["name"].lower()))

    def buat_direktori(self, name, parent_id):
        self._require()
        name = name.strip("/")
        if not name:
            raise VFSError("Nama folder harus di isi.")
        
        for ino in self.meta["inodes"].values():
            if ino["name"] == name and ino["parent"] == parent_id:
                raise VFSError(f"Folder '{name}' sudah ada di direktori ini.")

        inode_id = self.meta["next_inode"]
        self.meta["next_inode"] += 1
        self.meta["inodes"][str(inode_id)] = {
            "id": inode_id, "name": name, "type": "dir", "parent": parent_id,
            "size": 0, "blocks": [], "created_at": str(datetime.now().strftime("%Y-%m-%d %H:%M"))
        }
        self._save_meta()

    def create_and_write(self, name, content, parent_id):
        self._require()
        name = name.strip("/")
        if not name:
            raise VFSError("Nama file tidak boleh kosong.")

        for ino in self.meta["inodes"].values():
            if ino["name"] == name and ino["parent"] == parent_id:
                raise VFSError(f"Nama '{name}' sudah digunakan di direktori ini.")

        if content is None:
            content = ""
        if isinstance(content, (list, tuple)):
            content = "".join(map(str, content))

        data = str(content).encode("utf-8")
        size = len(data)
        
        needed = math.ceil(size / DEFAULT_BLOCK_SIZE) if size > 0 else 1
        if needed > len(self.meta["free_blocks"]):
            raise VFSError("Ruang disk tidak cukup")

        blocks = self.meta["free_blocks"][:needed]
        self.meta["free_blocks"] = self.meta["free_blocks"][needed:]

        inode_id = self.meta["next_inode"]
        self.meta["next_inode"] += 1
        
        self.meta["inodes"][str(inode_id)] = {
            "id": inode_id, "name": name, "type": "file", "parent": parent_id,
            "size": size, "blocks": blocks, "created_at": str(datetime.now().strftime("%Y-%m-%d %H:%M"))
        }

        if size > 0 and blocks:
            with open(self.disk_path, "r+b") as f:
                for i, b_no in enumerate(blocks):
                    f.seek(HEADER_SIZE + b_no * DEFAULT_BLOCK_SIZE)
                    chunk = data[i * DEFAULT_BLOCK_SIZE : (i + 1) * DEFAULT_BLOCK_SIZE]
                    f.write(chunk)
        
        self._save_meta()

    def read_file(self, name, current_dir_id):
        self._require()
        target = None
        for ino in self.meta["inodes"].values():
            if ino["name"] == name and ino["parent"] == current_dir_id and ino["type"] == "file":
                target = ino
                break
        if not target:
            raise VFSError(f"File '{name}' tidak ditemukan.")

        if target["size"] == 0 or not target["blocks"]:
            return "(File ini kosong)"

        data_bytes = bytearray()
        with open(self.disk_path, "rb") as f:
            for b_no in target["blocks"]:
                f.seek(HEADER_SIZE + b_no * DEFAULT_BLOCK_SIZE)
                data_bytes.extend(f.read(DEFAULT_BLOCK_SIZE))

        actual_data = bytes(data_bytes[:target["size"]])
        
        try:
            return actual_data.decode("utf-8")
        except UnicodeDecodeError:
            return actual_data.decode("latin-1", errors="replace")

    def copy_file(self, src_name, dest_name, current_dir_id):
        self._require()
        src = None
        for ino in self.meta["inodes"].values():
            if ino["name"] == src_name and ino["parent"] == current_dir_id:
                src = ino
                break
        if not src or src["type"] == "dir":
            raise VFSError("File tidak ditemukan atau merupakan folder.")

        content = self.read_file(src_name, current_dir_id)
        self.create_and_write(dest_name, content, current_dir_id)

    def move_file(self, name, current_dir_id, target_parent_id):
        self._require()
        target = None
        for ino_id, ino in self.meta["inodes"].items():
            if ino["name"] == name and ino["parent"] == current_dir_id:
                target = ino
                break
        
        if not target:
            raise VFSError(f"file '{name}' tidak ditemukan di direktori ini.")

        for ino in self.meta["inodes"].values():
            if ino["parent"] == target_parent_id and ino["name"] == name:
                raise VFSError(f"file dengan nama '{name}' sudah ada di direktori tujuan")

        target["parent"] = target_parent_id
        self._save_meta()

    def delete_item(self, name, current_dir_id):
        self._require()
        target_id = None
        target_inode = None
        for ino_id, ino in self.meta["inodes"].items():
            if ino["name"] == name and ino["parent"] == current_dir_id:
                target_id = ino_id
                target_inode = ino
                break
        if not target_inode:
            raise VFSError("Item tidak ditemukan.")

        if target_inode["type"] == "dir":
            for ino in self.meta["inodes"].values():
                if ino["parent"] == target_inode["id"]:
                    raise VFSError("Folder tidak kosong, Hapus isi folder terlebih dahulu.")

        if target_inode["type"] == "file":
            self.meta["free_blocks"].extend(target_inode["blocks"])
            self.meta["free_blocks"].sort()

        del self.meta["inodes"][target_id]
        self._save_meta()

    def get_statistik(self):
        self._require()
        total_size = self.meta["disk_size"]
        block_size = self.meta["block_size"]
        total_blocks = self.meta["total_blocks"]
        free_blocks_count = len(self.meta["free_blocks"])
        used_blocks_count = total_blocks - free_blocks_count
        used_inodes = len(self.meta["inodes"]) - 1
        
        return {
            "total_size": total_size,
            "block_size": block_size,
            "total_blocks": total_blocks,
            "used_blocks": used_blocks_count,
            "free_blocks": free_blocks_count,
            "used_inodes": used_inodes,
            "max_inodes": MAX_INODES,
            "used_bytes": used_blocks_count * block_size,
            "free_bytes": free_blocks_count * block_size
        }


#jendela pop up untuk create file
class LargeCreateFileDialog(tk.Toplevel):
    def __init__(self, parent, current_path):
        super().__init__(parent)
        self.title("Buat & Tulis File Baru")
        self.geometry("460x360")
        self.configure(bg=COLOR_BG_MAIN)
        self.resizable(False, False)
        
        self.file_name = None
        self.file_content = None

        self.transient(parent)
        self.grab_set()

        tk.Label(self, text=f"Lokasi Path: {current_path}", font=("Arial", 10, "bold"), bg=COLOR_BG_MAIN, fg="#f6c23e").pack(pady=12)

        tk.Label(self, text="Nama File:", font=("Arial", 9, "bold"), bg=COLOR_BG_MAIN, fg=COLOR_TEXT).pack(anchor="w", padx=25)
        self.name_entry = tk.Entry(self, font=("Arial", 11), width=40)
        self.name_entry.pack(pady=5, padx=25)
        self.name_entry.focus()

        tk.Label(self, text="Isi Konten File:", font=("Arial", 9, "bold"), bg=COLOR_BG_MAIN, fg=COLOR_TEXT).pack(anchor="w", padx=25, pady=(5, 0))
        
        self.content_text = tk.Text(self, font=("Arial", 10), width=40, height=8, wrap=tk.WORD)
        self.content_text.pack(pady=5, padx=25, fill=tk.BOTH, expand=True)

        btn_frame = tk.Frame(self, bg=COLOR_BG_MAIN)
        btn_frame.pack(pady=12)

        tk.Button(btn_frame, text="Simpan", command=self.on_save, bg=COLOR_BTN_SUCCESS, fg=COLOR_TEXT, width=12, relief="flat").pack(side=tk.LEFT, padx=8)
        tk.Button(btn_frame, text="Batal", command=self.destroy, bg=COLOR_BTN_DANGER, fg=COLOR_TEXT, width=12, relief="flat").pack(side=tk.LEFT, padx=8)

    def on_save(self):
        name = self.name_entry.get().strip()
        content = self.content_text.get("1.0", tk.END).strip()
        if not name:
            messagebox.showerror("Error", "Nama file harus di isi", parent=self)
            return
        self.file_name = name
        self.file_content = content
        self.destroy()


class VFSGUI:
    def __init__(self, root):
        self.root = root
        self.root.title("Virtual File System")
        self.root.geometry("880x520")
        self.root.configure(bg=COLOR_BG_MAIN)

        self.vfs = VirtualFileSystem()
        if not self.vfs.exists():
            self.vfs.format_disk(10)

        self.current_dir_id = 0
        self.current_path_str = "/"

        self.setup_ui()
        self.refresh_list()

    def setup_ui(self):
        title = tk.Label(self.root, text="📁 VIRTUAL FILE SYSTEM", font=("Arial", 14, "bold"), bg=COLOR_BG_MAIN, fg=COLOR_TEXT)
        title.pack(pady=5)

        # (Label path atas sudah disembunyikan/dihapus sesuai permintaan)

        btn_frame = tk.Frame(self.root, bg=COLOR_BG_MAIN)
        btn_frame.pack(pady=5)

        tk.Button(btn_frame, text="⚙️ Format Disk", command=self.gui_format, bg="#e74a3b", fg=COLOR_TEXT, width=13, relief="flat").grid(row=0, column=0, padx=2)
        tk.Button(btn_frame, text="📁 buatdirektori", command=self.gui_buat_direktori, bg=COLOR_BTN_PRIMARY, fg=COLOR_TEXT, width=10, relief="flat").grid(row=0, column=1, padx=2)
        tk.Button(btn_frame, text="📄 Create/Write", command=self.gui_create_write, bg=COLOR_BTN_SUCCESS, fg=COLOR_TEXT, width=12, relief="flat").grid(row=0, column=2, padx=2)
        tk.Button(btn_frame, text="📖 Read", command=self.gui_read, bg=COLOR_BTN_SUCCESS, fg=COLOR_TEXT, width=10, relief="flat").grid(row=0, column=3, padx=2)
        tk.Button(btn_frame, text="📋 Copy", command=self.gui_copy, bg=COLOR_BTN_WARNING, fg="#000", width=8, relief="flat").grid(row=0, column=4, padx=2)
        tk.Button(btn_frame, text="🚚 Move", command=self.gui_move, bg=COLOR_BTN_WARNING, fg="#000", width=8, relief="flat").grid(row=0, column=5, padx=2)
        tk.Button(btn_frame, text="📊 Info/Stat", command=self.gui_info, bg="#36b9cc", fg=COLOR_TEXT, width=10, relief="flat").grid(row=0, column=6, padx=2)
        tk.Button(btn_frame, text="🗑️ Delete", command=self.gui_delete, bg="#858796", fg=COLOR_TEXT, width=11, relief="flat").grid(row=0, column=7, padx=2)

        nav_frame = tk.Frame(self.root, bg=COLOR_BG_MAIN)
        nav_frame.pack(fill=tk.X, padx=25, pady=2)
        self.btn_back = tk.Button(nav_frame, text="⬅ Kembali ke home", command=self.go_back, bg="#4e73df", fg=COLOR_TEXT, relief="flat")
        self.btn_back.pack(side=tk.LEFT)
        self.btn_back.pack_forget()

        table_frame = tk.Frame(self.root, bg=COLOR_CARD, padx=10, pady=10)
        table_frame.pack(fill=tk.BOTH, expand=True, padx=20, pady=5)

        columns = ("Tipe", "Nama Item", "Ukuran", "Waktu Dibuat")
        self.tree = ttk.Treeview(table_frame, columns=columns, show="headings", height=10)
        
        for col in columns:
            self.tree.heading(col, text=col)
            self.tree.column(col, width=180, anchor=tk.CENTER)

        self.tree.bind("<Double-1>", self.on_item_double_click)

        scrollbar = ttk.Scrollbar(table_frame, orient=tk.VERTICAL, command=self.tree.yview)
        self.tree.configure(yscroll=scrollbar.set)

        self.tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

    def get_folder_info(self, folder_id):
        count = 0
        total_size = 0
        for inode in self.vfs.meta["inodes"].values():
            if inode["parent"] == folder_id:
                count += 1
                if inode["type"] == "file":
                    total_size += inode["size"]
        return count, total_size

    def refresh_list(self):
        for item in self.tree.get_children():
            self.tree.delete(item)
        try:
            items = self.vfs.list_dir(self.current_dir_id)
            for item in items:
                tipe = "FOLDER" if item["type"] == "dir" else "FILE"
                
                if item["type"] == "dir":
                    count, total_bytes = self.get_folder_info(item["id"])
                    size = f"{count} item ({total_bytes} byte)"
                else:
                    size = f"{item['size']} byte"
                    
                self.tree.insert("", tk.END, values=(tipe, item["name"], size, item["created_at"]))
            
            if self.current_dir_id != 0:
                self.btn_back.pack(side=tk.LEFT)
            else:
                self.btn_back.pack_forget()
        except Exception as e:
            messagebox.showerror("Error", str(e))

    def on_item_double_click(self, event):
        selected = self.tree.selection()
        if not selected:
            return
        item = self.tree.item(selected)['values']
        tipe, name = item[0], item[1]

        if tipe == "FOLDER":
            for ino in self.vfs.meta["inodes"].values():
                if ino["name"] == name and ino["parent"] == self.current_dir_id and ino["type"] == "dir":
                    self.current_dir_id = ino["id"]
                    if self.current_path_str == "/":
                        self.current_path_str = f"/{name}"
                    else:
                        self.current_path_str = f"{self.current_path_str}/{name}"
                    self.refresh_list()
                    break

    def go_back(self):
        if self.current_dir_id == 0:
            return
        parent_id = 0
        for ino in self.vfs.meta["inodes"].values():
            if ino["id"] == self.current_dir_id:
                parent_id = ino["parent"]
                break
        
        self.current_dir_id = parent_id
        parts = self.current_path_str.strip("/").split("/")
        if len(parts) > 1:
            self.current_path_str = "/" + "/".join(parts[:-1])
        else:
            self.current_path_str = "/"
        self.refresh_list()

    def gui_format(self):
        if messagebox.askyesno("Konfirmasi Format", "Format ulang akan menghapus seluruh data dan membuat disk baru serta Superblock. Lanjutkan?"):
            try:
                self.vfs.format_disk(10)
                self.current_dir_id = 0
                self.current_path_str = "/"
                self.refresh_list()
                messagebox.showinfo("Sukses", "Disk baru berhasil dibuat!")
            except Exception as e:
                messagebox.showerror("Error", str(e))

    def gui_buat_direktori(self):
        import tkinter.simpledialog as sd
        name = sd.askstring("Mkdir", f"Buat folder baru di direktori", parent=self.root)
        if name:
            try:
                self.vfs.buat_direktori(name, self.current_dir_id)
                self.refresh_list()
                messagebox.showinfo("Sukses", f"Folder '{name}' berhasil dibuat.")
            except Exception as e:
                messagebox.showerror("Error", str(e))

    def gui_create_write(self):
        dialog = LargeCreateFileDialog(self.root, self.current_path_str)
        self.root.wait_window(dialog)
        
        if dialog.file_name:
            try:
                self.vfs.create_and_write(dialog.file_name, dialog.file_content, self.current_dir_id)
                self.refresh_list()
                messagebox.showinfo("Sukses", f"File '{dialog.file_name}' berhasil dibuat dan diisi!")
            except Exception as e:
                messagebox.showerror("Error", str(e))

    def gui_read(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showwarning("Peringatan", "Pilih file dari tabel yang ingin dibaca")
            return
        item = self.tree.item(selected)['values']
        if item[0] == "FOLDER":
            messagebox.showerror("Error", "Item yang dipilih adalah folder.")
            return
        
        name = item[1]
        try:
            content = self.vfs.read_file(name, self.current_dir_id)
            messagebox.showinfo(f"Isi File: {name}", content)
        except Exception as e:
            messagebox.showerror("Error", str(e))

    def gui_copy(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showwarning("Peringatan", "Pilih file yang ingin di-copy!")
            return
        item = self.tree.item(selected)['values']
        if item[0] == "FOLDER":
            messagebox.showerror("Error", "Fitur copy hanya untuk file.")
            return
        
        src_name = item[1]
        import tkinter.simpledialog as sd
        dest_name = sd.askstring("Copy", f"Nama file salinan baru untuk '{src_name}':", initialvalue=src_name + "_copy", parent=self.root)
        if dest_name:
            try:
                self.vfs.copy_file(src_name, dest_name, self.current_dir_id)
                self.refresh_list()
                messagebox.showinfo("Sukses", f"File berhasil disalin menjadi '{dest_name}'.")
            except Exception as e:
                messagebox.showerror("Error", str(e))

    def gui_move(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showwarning("Peringatan", "Pilih file/folder yang ingin di move")
            return
        item = self.tree.item(selected)['values']
        name = item[1]

        folders = {"/ (Root Utama)": 0}
        for ino in self.vfs.meta["inodes"].values():
            if ino["type"] == "dir" and ino["id"] != self.current_dir_id:
                folders[ino["name"]] = ino["id"]

        import tkinter.simpledialog as sd
        dest_choice = sd.askstring("Move Item", 
            f"Pindahkan '{name}' ke folder tujuan:\n\nPilihan folder:\n- " + "\n- ".join(folders.keys()), parent=self.root
        )

        if dest_choice in folders:
            target_parent_id = folders[dest_choice]
            try:
                self.vfs.move_file(name, self.current_dir_id, target_parent_id)
                self.refresh_list()
                messagebox.showinfo("Sukses", f"'{name}' berhasil dipindahkan ke '{dest_choice}'.")
            except Exception as e:
                messagebox.showerror("Error", str(e))
        elif dest_choice is not None:
            messagebox.showerror("Error", "Folder tujuan tidak valid!")

    def gui_info(self):
        try:
            st = self.vfs.get_statistik()
            msg = (
                f"📦 Kapasitas Total Disk : {st['total_size'] / (1024*1024):.2f} MB\n"
                f"🧱 Ukuran Blok         : {st['block_size']} byte\n"
                f"📊 Total Blok Tersedia : {st['total_blocks']}\n"
                f"❌ Blok Terpakai       : {st['used_blocks']}\n"
                f"✅ Sisa Blok Kosong    : {st['free_blocks']}\n"
                f"📂 Inode Terpakai      : {st['used_inodes']} / {st['max_inodes']}\n"
                f"💾 Ruang Data Terpakai : {st['used_bytes']} byte\n"
                f"🗄️ Sisa Ruang Kosong   : {st['free_bytes']} byte"
            )
            messagebox.showinfo("Informasi VFS", msg)
        except Exception as e:
            messagebox.showerror("Error", str(e))

    def gui_delete(self):
        selected = self.tree.selection()
        if not selected:
            messagebox.showwarning("Peringatan", "Pilih file/folder yang ingin dihapus!")
            return
        item = self.tree.item(selected)['values']
        name = item[1]
        
        if messagebox.askyesno("Konfirmasi Hapus", f"Yakin ingin menghapus '{name}'?"):
            try:
                self.vfs.delete_item(name, self.current_dir_id)
                self.refresh_list()
                messagebox.showinfo("Sukses", f"'{name}' berhasil dihapus.")
            except Exception as e:
                messagebox.showerror("Error", str(e))


if __name__ == "__main__":
    root = tk.Tk()
    app = VFSGUI(root)
    root.mainloop()