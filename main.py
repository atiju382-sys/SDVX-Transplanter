import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import xml.etree.ElementTree as ET
import os
import shutil
import re
import copy
import threading
import sys

# --- 設定 ---
if getattr(sys, 'frozen', False):
    SCRIPT_DIR = os.path.dirname(sys.executable)
else:
    SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))

DEFAULT_HDD1_XML = os.path.join(SCRIPT_DIR, "hdd1.xml")
DEFAULT_HDD2_XML = os.path.join(SCRIPT_DIR, "hdd2.xml")
DEFAULT_SRC_ROOT = os.path.join(SCRIPT_DIR, "hdd2_music")
OUTPUT_DIR = os.path.join(SCRIPT_DIR, "Output_Pack")

# [V60 修復] 補回這兩個關鍵對照表
SUFFIX_MAP_SRC = {
    "_nov": "novice", "_1n": "novice",
    "_adv": "advanced", "_2a": "advanced",
    "_exh": "exhaust", "_3e": "exhaust",
    "_inf": "infinite", "_4i": "infinite", "_grv": "infinite", "_hvn": "infinite", "_vvd": "infinite",
    "_mxm": "maximum", "_5m": "maximum", "_xcd": "maximum",
    "_inf_2": "infinite", "_grv_2": "infinite"
}

DIFF_SUFFIX_MAP = {
    "novice":   ["_nov", "_1n"],
    "advanced": ["_adv", "_2a"],
    "exhaust":  ["_exh", "_3e"],
    "infinite": ["_inf", "_4i", "_grv", "_hvn", "_vvd", "_inf_2"],
    "maximum":  ["_mxm", "_5m", "_xcd"]
}

SUFFIX_MAP_NEW = {
    "novice": "_1n", "advanced": "_2a", "exhaust": "_3e", "infinite": "_4i", "maximum": "_5m"
}

# --- 核心邏輯 ---

def load_xml_clean(filename):
    if not os.path.exists(filename): return None
    try:
        with open(filename, 'r', encoding='cp932', errors='ignore') as f:
            content = f.read()
            content = re.sub(r'<\?xml.*?\?>', '', content)
            return ET.fromstring(content)
    except: return None

def get_max_difficulty(music_node):
    diff_node = music_node.find('difficulty')
    max_lv = 0
    if diff_node is not None:
        for d in ['novice', 'advanced', 'exhaust', 'infinite', 'maximum']:
            val_node = diff_node.find(f'{d}/difnum')
            if val_node is None: val_node = diff_node.find(f'{d}/level')
            if val_node is not None and val_node.text:
                try:
                    lv = int(val_node.text)
                    if lv > max_lv: max_lv = lv
                except: pass
    return max_lv

def find_src_folder_smart(base_dir, song_id):
    if not os.path.exists(base_dir): return None
    candidates = [str(song_id).zfill(4), str(song_id).zfill(5), str(song_id)]
    for d in os.listdir(base_dir):
        fp = os.path.join(base_dir, d)
        if not os.path.isdir(fp): continue
        for c in candidates:
            if d == c or d.startswith(f"{c}_") or d.startswith(f"{c} "): return fp
    return None

def find_real_host_folder(base_dir, song_id):
    if not os.path.exists(base_dir): return None
    z, r = str(song_id).zfill(4), str(song_id)
    for d in os.listdir(base_dir):
        if not os.path.isdir(os.path.join(base_dir, d)): continue
        if d.startswith(f"{z}_") or d == z: return d
        if d.startswith(f"{r}_") or d == r: return d
    return None

def scan_target_files(folder_path):
    mapping = {}
    if not os.path.exists(folder_path): return mapping
    for f in os.listdir(folder_path):
        mapping[f.lower()] = f
    return mapping

def set_text(node, tag, val):
    t = node.find(tag)
    if t is not None: t.text = str(val)
    else:
        if tag in ['title_name', 'artist_name']:
            ET.SubElement(node, tag).text = str(val)

def copy_radar(src_node, tgt_node):
    if src_node is None or tgt_node is None: return
    s_rad = src_node.find("radar")
    t_rad = tgt_node.find("radar")
    if t_rad is None and s_rad is not None:
        tgt_node.append(copy.deepcopy(s_rad))
    elif s_rad is not None and t_rad is not None:
        for k in ['notes','peak','tsumami','tricky','hand-trip','one-hand']:
            v = s_rad.find(k)
            if v is not None:
                tv = t_rad.find(k)
                if tv is not None: tv.text = v.text

# --- GUI ---

class SDVXTransplanterApp:
    def __init__(self, root):
        self.root = root
        self.root.title("SDVX 移植手術台 V60 (Debug修復版)")
        self.root.geometry("1100x850")
        self.hdd1_data = []
        self.hdd2_data = []

        top_frame = tk.LabelFrame(root, text="檔案與路徑設定", padx=10, pady=10)
        top_frame.pack(side=tk.TOP, fill=tk.X, padx=10, pady=5)

        self.create_file_selector(top_frame, "HDD1 XML (Target):", DEFAULT_HDD1_XML, True)
        self.entry_xml1 = self.last_entry
        self.create_file_selector(top_frame, "HDD2 XML (Source):", DEFAULT_HDD2_XML, True)
        self.entry_xml2 = self.last_entry
        self.create_file_selector(top_frame, "HDD1 原始音樂資料夾 (Target):", r"contents\data\music", False)
        self.entry_tgt_dir = self.last_entry
        self.create_file_selector(top_frame, "HDD2 來源音樂資料夾 (Source):", DEFAULT_SRC_ROOT, False)
        self.entry_src_dir = self.last_entry

        tk.Button(top_frame, text="讀取 XML 資料庫", command=self.load_data, bg="#eeeeee", font=("Arial", 10, "bold")).pack(pady=10)

        paned = tk.PanedWindow(root, orient=tk.HORIZONTAL, sashrelief=tk.RAISED)
        paned.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        left_frame = tk.LabelFrame(paned, text="HDD1 犧牲品 (Target)", padx=5, pady=5)
        paned.add(left_frame, width=540)
        scroll_l = ttk.Scrollbar(left_frame, orient="vertical")
        scroll_l.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree_hdd1 = ttk.Treeview(left_frame, show="headings", selectmode="extended", yscrollcommand=scroll_l.set)
        self.tree_hdd1["columns"] = ("ID", "Title", "MaxLv")
        self.tree_hdd1.heading("ID", text="ID", command=lambda: self.sort_tree(self.tree_hdd1, "ID", False))
        self.tree_hdd1.heading("Title", text="歌名", command=lambda: self.sort_tree(self.tree_hdd1, "Title", False))
        self.tree_hdd1.heading("MaxLv", text="Lv", command=lambda: self.sort_tree(self.tree_hdd1, "MaxLv", False))
        self.tree_hdd1.column("ID", width=60, anchor="center")
        self.tree_hdd1.column("MaxLv", width=40, anchor="center")
        self.tree_hdd1.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll_l.config(command=self.tree_hdd1.yview)
        self.tree_hdd1.bind("<<TreeviewSelect>>", self.update_selection_counts)

        right_frame = tk.LabelFrame(paned, text="HDD2 來源 (Source)", padx=5, pady=5)
        paned.add(right_frame, width=540)
        scroll_r = ttk.Scrollbar(right_frame, orient="vertical")
        scroll_r.pack(side=tk.RIGHT, fill=tk.Y)
        self.tree_hdd2 = ttk.Treeview(right_frame, show="headings", selectmode="extended", yscrollcommand=scroll_r.set)
        self.tree_hdd2["columns"] = ("ID", "Title", "MaxLv")
        self.tree_hdd2.heading("ID", text="ID", command=lambda: self.sort_tree(self.tree_hdd2, "ID", False))
        self.tree_hdd2.heading("Title", text="歌名", command=lambda: self.sort_tree(self.tree_hdd2, "Title", False))
        self.tree_hdd2.heading("MaxLv", text="Lv", command=lambda: self.sort_tree(self.tree_hdd2, "MaxLv", False))
        self.tree_hdd2.column("ID", width=60, anchor="center")
        self.tree_hdd2.column("MaxLv", width=40, anchor="center")
        self.tree_hdd2.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scroll_r.config(command=self.tree_hdd2.yview)
        self.tree_hdd2.bind("<<TreeviewSelect>>", self.update_selection_counts)

        self.lbl_status = tk.Label(right_frame, text="Target: 0 | Source: 0", font=("Arial", 10))
        self.lbl_status.pack(side=tk.BOTTOM)
        self.status_label = tk.Label(root, text="準備就緒", bg="#f0f0f0", fg="blue")
        self.status_label.pack(side=tk.BOTTOM, pady=5)
        self.btn_run = tk.Button(root, text="執行移植 (Start)", bg="#dddddd", font=("Arial", 12, "bold"), 
                  state=tk.DISABLED, command=self.on_execute)
        self.btn_run.pack(side=tk.BOTTOM, pady=5, ipadx=20)

    def create_file_selector(self, parent, label_text, default_val, is_file):
        f = tk.Frame(parent)
        f.pack(fill=tk.X, pady=2)
        tk.Label(f, text=label_text, width=25, anchor='w').pack(side=tk.LEFT)
        entry = tk.Entry(f)
        entry.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=5)
        entry.insert(0, default_val)
        cmd = lambda: self.browse_file(entry) if is_file else self.browse_dir(entry)
        tk.Button(f, text="瀏覽", command=cmd).pack(side=tk.LEFT)
        self.last_entry = entry
    def browse_file(self, entry):
        f = filedialog.askopenfilename(filetypes=[("XML files", "*.xml"), ("All files", "*.*")])
        if f: entry.delete(0, tk.END); entry.insert(0, f)
    def browse_dir(self, entry):
        d = filedialog.askdirectory()
        if d: entry.delete(0, tk.END); entry.insert(0, d)
    def sort_tree(self, tree, col, reverse):
        l = [(tree.set(k, col), k) for k in tree.get_children('')]
        try: l.sort(key=lambda t: int(t[0]), reverse=reverse)
        except: l.sort(reverse=reverse)
        for index, (val, k) in enumerate(l): tree.move(k, '', index)
        tree.heading(col, command=lambda: self.sort_tree(tree, col, not reverse))
    def update_selection_counts(self, event=None):
        c1 = len(self.tree_hdd1.selection()); c2 = len(self.tree_hdd2.selection())
        self.lbl_status.config(text=f"Target: {c1} | Source: {c2}")
        if c1 == c2 and c1 > 0: self.btn_run.config(state=tk.NORMAL, bg="#ccffcc", text=f"執行移植 ({c1} 首)")
        else: self.btn_run.config(state=tk.DISABLED, bg="#dddddd", text="數量不符")

    def load_data(self):
        self.status_label.config(text="讀取中...", fg="orange"); self.root.update()
        if not os.path.exists(self.entry_xml1.get()) or not os.path.exists(self.entry_xml2.get()): return
        self.root_hdd1 = load_xml_clean(self.entry_xml1.get())
        self.root_hdd2 = load_xml_clean(self.entry_xml2.get())
        def parse(root):
            res = []
            for music in root.findall("music"):
                mid = music.get("id"); info = music.find("info")
                title = info.findtext("title_name") if info is not None else "?"
                max_lv = get_max_difficulty(music)
                res.append({"id": mid, "title": title, "max_lv": max_lv})
            res.sort(key=lambda x: int(x["id"])); return res
        self.hdd1_data = parse(self.root_hdd1); self.hdd2_data = parse(self.root_hdd2)
        self.tree_hdd1.delete(*self.tree_hdd1.get_children())
        for x in self.hdd1_data: self.tree_hdd1.insert("", "end", values=(x["id"], x["title"], x["max_lv"]))
        self.tree_hdd2.delete(*self.tree_hdd2.get_children())
        for x in self.hdd2_data: self.tree_hdd2.insert("", "end", values=(x["id"], x["title"], x["max_lv"]))
        self.status_label.config(text=f"讀取完成", fg="green"); self.update_selection_counts()

    def on_execute(self):
        sel_hdd1 = self.tree_hdd1.selection(); sel_hdd2 = self.tree_hdd2.selection()
        mapping = []
        for i in range(len(sel_hdd1)):
            tgt_id = str(self.tree_hdd1.item(sel_hdd1[i])['values'][0])
            src_id = str(self.tree_hdd2.item(sel_hdd2[i])['values'][0])
            mapping.append((src_id, tgt_id))
        if not messagebox.askyesno("確認", f"確定要移植 {len(mapping)} 首歌嗎？"): return
        self.status_label.config(text="處理中...", fg="red"); self.root.update()
        t = threading.Thread(target=self.run_process, args=(mapping,)); t.start()

    def run_process(self, mapping):
        try:
            self.run_backend_logic(mapping)
            self.root.after(0, lambda: messagebox.showinfo("成功", "移植完成！請將 Output_Pack 覆蓋進遊戲。\n\n【重要】\nWindows 詢問是否取代檔案時，\n請務必選擇「是 (取代)」！"))
            self.root.after(0, lambda: self.status_label.config(text="移植完成！", fg="green"))
        except Exception as e:
            print(e)
            self.root.after(0, lambda: messagebox.showerror("錯誤", str(e)))

    def run_backend_logic(self, mapping):
        tgt_root_dir = self.entry_tgt_dir.get(); src_root_dir = self.entry_src_dir.get()
        out_music_dir = os.path.join(OUTPUT_DIR, "contents", "data", "music")
        out_xml_dir = os.path.join(OUTPUT_DIR, "contents", "data", "others")
        
        if os.path.exists(OUTPUT_DIR): shutil.rmtree(OUTPUT_DIR)
        os.makedirs(out_music_dir); os.makedirs(out_xml_dir)

        root_out = load_xml_clean(self.entry_xml1.get())
        root_src = load_xml_clean(self.entry_xml2.get())
        map_out = {m.get('id'): m for m in root_out.findall("music")}
        map_src = {m.get('id'): m for m in root_src.findall("music")}

        for src_id, tgt_id in mapping:
            print(f"Processing: Source[{src_id}] -> Target[{tgt_id}]")
            # [Fix] 使用 is not None 檢查
            t_node = map_out.get(tgt_id); s_node = map_src.get(src_id)
            if t_node is None or s_node is None: continue

            # 1. 宿主鎖定
            host_label = find_real_host_folder(tgt_root_dir, tgt_id)
            t_info = t_node.find("info")
            if not host_label: host_label = t_info.findtext("label")
            if not host_label: host_label = f"{str(tgt_id).zfill(4)}_custom"
            
            final_tgt_path = os.path.join(out_music_dir, host_label)
            os.makedirs(final_tgt_path, exist_ok=True)
            existing_files = {}
            if host_label:
                rp = os.path.join(tgt_root_dir, host_label)
                if os.path.exists(rp): existing_files = scan_target_files(rp)

            # XML Label
            l_node = t_info.find("label")
            if l_node is None: l_node = ET.SubElement(t_info, "label"); l_node.set("__type", "str")
            l_node.text = host_label

            # 2. Info
            s_info = s_node.find("info")
            for tag in ["title_name", "title_yomigana", "artist_name", "artist_yomigana"]:
                val = s_info.findtext(tag); 
                if val: set_text(t_info, tag, val)
            for tag in ["bpm_max", "bpm_min", "distribution_date", "volume", "bg_no", "genre"]:
                val_node = s_info.find(tag)
                if val_node is not None:
                    t_tag = t_info.find(tag)
                    if t_tag is None: t_tag = ET.SubElement(t_info, tag); 
                    if "__type" in val_node.attrib: t_tag.set("__type", val_node.attrib["__type"])
                    t_tag.text = val_node.text

            # 3. Difficulty (Scorched Earth)
            s_diff = s_node.find("difficulty"); t_diff = t_node.find("difficulty")
            # [Fix] 檢查 is not None
            if s_diff is not None and t_diff is not None:
                tpl = t_diff.find('novice') or t_diff.find('exhaust')
                active_diffs = []

                for d in ['novice', 'advanced', 'exhaust', 'infinite', 'maximum']:
                    s_lv_node = s_diff.find(f"{d}/difnum")
                    if s_lv_node is None: s_lv_node = s_diff.find(f"{d}/level")
                    t_diff_node = t_diff.find(d)
                    
                    has_level = False
                    if s_lv_node is not None and s_lv_node.text:
                        try:
                            if int(s_lv_node.text) > 0: has_level = True
                        except: pass

                    if has_level:
                        active_diffs.append(d)
                        if t_diff_node is None and tpl is not None:
                            new_node = copy.deepcopy(tpl); new_node.tag = d
                            t_diff.append(new_node); t_diff_node = new_node
                        
                        if t_diff_node is not None:
                            dn = t_diff_node.find("difnum")
                            if dn is None: dn = ET.SubElement(t_diff_node, "difnum")
                            dn.text = s_lv_node.text
                            for meta in ["illustrator", "effected_by"]:
                                m_val = s_diff.find(f"{d}/{meta}")
                                if m_val is not None: set_text(t_diff_node, meta, m_val.text)
                            copy_radar(s_diff.find(d), t_diff_node)
                    else:
                        if t_diff_node is not None:
                            dn = t_diff_node.find("difnum")
                            if dn is None: dn = t_diff_node.find("level")
                            if dn is not None: dn.text = "0"

            # 4. File Transfer
            src_path = find_src_folder_smart(src_root_dir, src_id)
            if src_path:
                # Jacket Infection
                best_jk = None
                for i in range(5, 0, -1):
                    for f in os.listdir(src_path):
                        if f"_{i}.png" in f and "jk_" in f and f.endswith(".png"):
                            best_jk = os.path.join(src_path, f); break
                    if best_jk: break
                
                if best_jk:
                    overwritten = False
                    for ex in existing_files:
                        if "jk_" in ex and ex.endswith(".png"):
                            shutil.copy2(best_jk, os.path.join(final_tgt_path, existing_files[ex]))
                            overwritten = True
                    if not overwritten:
                        shutil.copy2(best_jk, os.path.join(final_tgt_path, f"jk_{host_label}_1.png"))

                # Audio
                src_audio = None; src_prev = None
                src_charts = {} 
                for f in os.listdir(src_path):
                    fl = f.lower(); fp = os.path.join(src_path, f)
                    if (fl.endswith(".2dx") or fl.endswith(".s3v")) and "_pre" not in fl: src_audio = fp
                    elif "_pre" in fl: src_prev = fp
                    elif fl.endswith(".vox"):
                        for sk, sname in SUFFIX_MAP_SRC.items():
                            if sk in fl: src_charts[sname] = fp; break
                
                if src_audio:
                    t_aud = existing_files.get("music")
                    # Manual lookup if key differs
                    if not t_aud:
                        for k, v in existing_files.items():
                            if (k.endswith(".2dx") or k.endswith(".s3v")) and "_pre" not in k: t_aud = v; break
                    shutil.copy2(src_audio, os.path.join(final_tgt_path, t_aud if t_aud else f"{host_label}.s3v"))

                if src_prev:
                    t_pre = existing_files.get("preview")
                    if not t_pre:
                        for k, v in existing_files.items():
                            if "_pre" in k: t_pre = v; break
                    shutil.copy2(src_prev, os.path.join(final_tgt_path, t_pre if t_pre else f"{host_label}_pre.s3v"))

                # Charts (Fix using DIFF_SUFFIX_MAP)
                for d_name in active_diffs:
                    if d_name not in src_charts: continue
                    
                    chart_path = src_charts[d_name]
                    target_name = None
                    valid_keys = DIFF_SUFFIX_MAP[d_name] # [Fix] This is now defined

                    for k, v in existing_files.items():
                        if not k.endswith(".vox"): continue
                        for vk in valid_keys:
                            if vk in k: target_name = v; break
                        if target_name: break
                    
                    if not target_name: target_name = f"{host_label}{SUFFIX_MAP_NEW[d_name]}.vox"
                    print(f"   [Chart] {d_name} -> {target_name}")
                    shutil.copy2(chart_path, os.path.join(final_tgt_path, target_name))

        xml_bytes = ET.tostring(root_out, encoding="cp932")
        if xml_bytes.startswith(b"<?xml"): xml_bytes = xml_bytes.split(b"?>", 1)[1].strip()
        with open(os.path.join(out_xml_dir, "music_db.xml"), "wb") as f:
            f.write(b'<?xml version="1.0" encoding="Shift-JIS"?>\n')
            f.write(xml_bytes)

if __name__ == "__main__":
    root = tk.Tk()
    app = SDVXTransplanterApp(root)
    root.mainloop()