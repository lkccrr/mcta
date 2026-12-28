/* ---------- 语言：简体中文 / English ---------- */
const LANG = (function () {
  const q = new URLSearchParams(location.search).get("lang");
  if (q) {
    const v = q.toLowerCase();
    if (v.indexOf("en") === 0) return "en";
    if (v.indexOf("zh") === 0) return "zh";
  }
  try {
    const saved = localStorage.getItem("mcta-lang");
    if (saved === "en" || saved === "zh") return saved;
  } catch (e) { /* 隐私模式忽略 */ }
  const tag = String(navigator.language || "").toLowerCase();
  const simp = tag === "zh" || tag === "zh-cn" || tag === "zh-hans" ||
    tag.indexOf("zh-cn-") === 0 || tag.indexOf("zh-hans-") === 0 ||
    tag === "zh-sg" || tag.indexOf("zh-sg-") === 0;
  return simp ? "zh" : "en";
})();
const IS_EN = LANG === "en";
try {
  if (new URLSearchParams(location.search).get("lang")) localStorage.setItem("mcta-lang", LANG);
} catch (e) { /* 隐私模式忽略 */ }

const I18N = {
  "McTa 文件服务": "McTa File Server",
  "晶塔 · Meta Crystal Toolkit & Analysis": "Meta Crystal Toolkit & Analysis",
  "运行目录": "Run directory",
  "输入路径后回车切换目录": "Enter a path, then press Enter to switch directory",
  "进入": "Enter",
  "输入路径": "Enter path",
  "回车切换目录": "Press Enter to switch directory",
  "读取中…": "Loading…",
  "正在渲染…": "Rendering…",
  "排队中，稍后重试…": "Queued, retrying…",
  "取消加载": "Cancel loading",
  "已取消加载": "Load cancelled",
  "完整轨迹已加载": "Full trajectory loaded",
  "运行账户": "Run as",
  "终端": "Terminal",
  "终端窗口": "Terminal window",
  "最小化终端": "Minimize terminal",
  "最小化": "Minimize",
  "最大化终端": "Maximize terminal",
  "还原到侧栏": "Dock to sidebar",
  "还原大小": "Restore size",
  "点击终端顶端栏可浮动为小窗口": "Click the terminal header to open a floating window",
  "已复制选中文字": "Selection copied",
  "已粘贴剪切板内容": "Pasted from clipboard",
  "剪切板为空": "Clipboard is empty",
  "无法读取剪切板": "Clipboard access denied",
  "连接中…": "Connecting…",
  "正在连接终端…": "Connecting to terminal…",
  "新建目录": "New folder",
  "新建文本": "New text file",
  "下载选中": "Download selected",
  "下载选中文件": "Download selected files",
  "浮窗": "Float",
  "浮动为小窗口": "Float as a small window",
  "还原到页面": "Dock back to page",
  "目录窗口": "Directory window",
  "点击顶栏可浮动为小窗口": "Click the header to float the directory panel",
  "点击顶栏可浮动为小窗口，再次点击还原": "Click the header to float as a small window; click again to dock",
  "点击顶栏还原到页面": "Click the header to dock back to the page",
  "目录面板已浮动": "Directory panel is now floating",
  "正在上传 ": "Uploading ",
  " 项…": " items…",
  "已上传 ": "Uploaded ",
  " 项": " items",
  "上传失败：": "Upload failed: ",
  "拖入文件或目录以上传": "Drop files or folders here to upload",
  "其他文件": "Other files",
  "名称": "Name",
  "类型": "Type",
  "大小": "Size",
  "修改时间": "Modified",
  "此目录为空": "This directory is empty",
  "许可": "License",
  "查看许可": "View license",
  "MIT License · 源码与问题反馈：": "MIT License · Source and issues:",
  "· 源码与问题反馈：": " · Source and issues:",
  "旋转": "Rotate",
  "Z轴 ▲": "Z axis ▲",
  "X 轴": "X axis",
  "Y 轴": "Y axis",
  "Z 轴": "Z axis",
  "缩放": "Zoom",
  "等值面": "Isosurface",
  "透明度": "Opacity",
  "视角：正交": "View: orthographic",
  "视角：透视": "View: perspective",
  "自适应": "Fit to view",
  "正对X": "Face X",
  "正对Y": "Face Y",
  "正对Z": "Face Z",
  "正对轴向": "Face axis",
  "总电荷密度": "Total charge density",
  "自旋密度": "Spin density",
  "重置": "Reset",
  "左键拖动旋转 · 滚轮缩放 · 中键拖动平移": "Left-drag to rotate · scroll to zoom · middle-drag to pan",
  "保存图片": "Save image",
  "保存图片到电脑": "Save image to computer",
  "存档": "Save state",
  "选中原子": "Select atoms",
  "取消选中原子": "Exit atom selection",
  "原子坐标": "Atom coordinates",
  "分数坐标": "Fractional",
  "笛卡尔坐标 (Å)": "Cartesian (Å)",
  "应用": "Apply",
  "删除原子": "Delete atom",
  "增加原子": "Add atom",
  "添加键和原子（按价键规则）": "Add bond and atom (by valence rules)",
  "添加碳环": "Add carbon ring",
  "请点击原子以添加键和原子": "Click an atom to add a bond and an atom",
  "请点击原子或空白区域以添加碳环": "Click an atom or empty space to add a carbon ring",
  "连续点击原子添加键和原子，Shift+点击或 Esc 结束": "Click atoms repeatedly to add bonds and atoms; Shift+click or Esc to finish",
  "已退出连续添加": "Continuous add finished",
  "元素名或符号": "Element name or symbol",
  "元素": "Element",
  "符号或名称": "Symbol or name",
  "固定": "Fix",
  "周期表": "Periodic table",
  "选择元素后自动填入对应输入框。": "Select an element to fill in the corresponding input field.",
  "撤销": "Undo",
  "恢复": "Redo",
  "撤销历史": "Undo history",
  "恢复历史": "Redo history",
  "撤销以下操作": "Undo these actions",
  "恢复以下操作": "Redo these actions",
  "添加原子": "Add atom",
  "移动/旋转": "Move / rotate",
  "修改元素": "Change element",
  "未知操作": "Unknown action",
  "操作": "Action",
  "请先选择原子": "Select an atom first",
  "修改所有选中原子的元素": "Change element of all selected atoms",
  "修改此原子的元素": "Change element of this atom",
  "删除所有选中原子": "Delete all selected atoms",
  "确定删除选中的 ": "Delete ",
  " 个原子吗？此操作不可恢复。": " selected atoms? This cannot be undone.",
  "分数坐标（晶格）": "Fractional coordinates (lattice)",
  "选中原子（Shift+框选 / Ctrl+点击；按钮模式弹坐标，未进入时只高亮；Shift+方向键旋转原子，Shift+Alt+方向键移动原子）": "Select atoms (Shift+drag a box / Ctrl+click; coordinates open in selection-button mode, highlight only otherwise; Shift+Arrow rotates atoms, Shift+Alt+Arrow moves atoms)",
  "添加原子": "Add atom",
  "需要晶格信息才能按分数坐标新增原子": "A lattice is required to add atoms by fractional coordinates",
  "元素名或符号无效": "Invalid element name or symbol",
  "新增原子失败": "Failed to add atom",
  "已新增原子": "Added atom ",
  "键级": "Bond order",
  "已按键添加原子": "Added bond and atom ",
  "已添加碳环": "Added carbon ring ",
  "新原子与其他原子重叠或距离过近，已取消添加": "New atom overlaps or is too close to another atom; addition cancelled",
  "所选原子的剩余价键不足，未添加原子": "Selected atom has insufficient remaining valence; no atom added",
  "已隐藏选中的键": "Hid selected bonds ",
  "密度显示中不可编辑原子": "Atoms cannot be edited while a density is displayed",
  "轨迹显示中不可编辑原子": "Atoms cannot be edited in trajectories",
  "密度显示中不可新增原子": "Atoms cannot be added while a density is displayed",
  "轨迹显示中不可新增原子": "Atoms cannot be added in trajectories",
  "多帧轨迹不可移动或旋转原子，仅可删除": "Atoms cannot be moved or rotated in trajectories; delete only",
  "关闭": "Close",
  "已存档": "State saved",
  "已存档 ": "Saved state ",
  "下载到电脑": "Download to computer",
  "大文本": "Large text",
  "大文本 · 只读分段加载": "Large text · read-only paged loading",
  "只读分段加载": "read-only paged loading",
  "跳转到行": "Go to line",
  "已加载": "Loaded",
  "行": "lines",
  "加载失败：": "Load failed: ",
  "尚未打开结构": "No structure is open",
  "不保存": "Don't save",
  "文件已修改": "File modified",
  "视图已调整": "3D view adjusted",
  "是否保存修改？": "Save changes?",
  "是否保存当前视图为图片？": "Save the current view as an image?",
  "是否存档修改？": "Save changes to state?",
  "是否存档当前视图？": "Save current view to state?",
  "结构已修改": "Structure modified",
  "是否存档当前结构？": "Save current structure?",
  "脱离页面显示": "Detach to separate window",
  "返回页面显示": "Return to page",
  "返回主页面": "Return to main window",
  "已脱离页面显示": "Detached to separate window",
  "已返回页面显示": "Returned to page",
  "当前没有独立窗口": "No detached window",
  "浏览器阻止了弹出窗口，请允许后重试": "Popup blocked; please allow popups and retry",
  "图片格式": "Image format",
  "分辨率倍数": "Resolution scale",
  "文件名": "File name",
  "取消": "Cancel",
  "保存": "Save",
  "确认": "Confirm",
  "确定": "OK",
  "目录": "Folder",
  "文件": "File",
  "文本": "Text",
  "图片": "Image",
  "已连接": "Connected",
  "结构文件": "Structure",
  "文本 / 二进制": "Text / binary",
  "滚轮缩放 · 拖动平移": "Scroll to zoom · drag to pan",
  "运行中任务": "Running Jobs",
  "暂无运行中任务": "No running jobs",
  "点击任务进入目录": "Click a job to open its directory",
  "折叠": "Collapse",
  "展开": "Expand",
  "隐藏浮窗": "Hide panel",
  "十六进制": "Hex",
  "仅显示前 {0} 字节（共 {1} 字节）": "Showing first {0} bytes (total {1} bytes)",
  "单击显示运行中任务": "Click to show running jobs",
  "拖动移动位置，点击折叠": "Drag to move, click to collapse",
  "下载": "Download",
  "已保存 ": "Saved ",
  "重命名 · ": "Rename · ",
  "名称不能为空": "Name cannot be empty",
  "已重命名为 ": "Renamed to ",
  "新建文本文件 · ": "New text file · ",
  "新建文本.txt": "untitled.txt",
  "输入文件名": "Enter a file name",
  "新建目录 · ": "New folder · ",
  "新建文件夹": "New folder",
  "输入目录名": "Enter a folder name",
  "请输入文件名": "Please enter a file name",
  "已创建 ": "Created ",
  "请输入目录名": "Please enter a folder name",
  "已创建目录 ": "Created folder ",
  "删除目录": "Delete folder",
  "删除文件": "Delete file",
  "确定删除 <b>": "Delete <b>",
  "</b> 吗？<br>此操作不可恢复。": "</b>?<br>This cannot be undone.",
  "删除": "Delete",
  "已删除 ": "Deleted ",
  "进入目录": "Open folder",
  "查看立体构型": "View 3D structure",
  "打开文本": "Open text",
  "查看图片": "View image",
  "打开": "Open",
  "重命名": "Rename",
  "该文件无法预览，长按可选择下载": "This file cannot be previewed; long-press to download",
  "该文件为二进制，无法在窗口中打开": "This binary file cannot be opened in the window",
  "暂停": "Pause",
  "播放": "Play",
  "倒放": "Play backward",
  "静音": "Mute",
  "取消静音": "Unmute",
  "PDF": "PDF",
  "音频": "Audio",
  "视频": "Video",
  "表格": "Table",
  "另存为支持固定原子的格式": "Save as a format that preserves fixed atoms",
  "当前格式不能保存固定原子": "Current format cannot save fixed atoms",
  "已存档视图，但固定原子信息已丢失": "View archived, but fixed atom information was lost",
  "另存为 (.xsd / POSCAR / CONTCAR)": "Save as (.xsd / POSCAR / CONTCAR)",
  "选择输出格式": "Choose output format",
  "已另存为": "Saved as",
  "另存失败": "Save failed",
  "文件只读且无法添加写权限": "The file is read-only and write permission could not be added",
  "只读文件无法添加写权限，是否另存为？": "Write permission could not be added to this read-only file. Save as a copy?",
  "已取消另存为": "Save as cancelled",
  "另存为失败：": "Save as failed: ",
  "Markdown": "Markdown",
  "空表格": "Empty table",
  "仅显示前 2000 行": "Only the first 2000 rows are shown",
  "当前浏览器不支持导出 ": "This browser cannot export ",
  "，请改用 PNG": "; use PNG instead",
  "已导出 ": "Exported ",
  "导出图片失败": "Failed to export image",
  "3Dmol 资源未加载，无法显示结构": "3Dmol failed to load; cannot show the structure",
  "当前浏览器不支持 WebGL，无法显示 3D 结构": "This browser does not support WebGL; cannot show the 3D structure",
  "连接中断，正在重试…": "Connection lost, retrying…",
  "已连接 · ": "Connected · ",
  "还原": "Restore",
  "放大": "Maximize",
  "缩回原始大小": "Restore original size",
  "放大到整个页面": "Maximize to full page",
  "还原弹窗": "Reset dialog",
  "关闭": "Close",
  "旋转轴": "Rotation axis",
  "旋转角度": "Rotation angle",
  "逆时针旋转": "Rotate counterclockwise",
  "顺时针旋转": "Rotate clockwise",
  "缩放比例": "Zoom step",
  "结构缩放": "Structure zoom",
  "左键平移": "Pan with left button",
  "左键平移（已开启）": "Left-button pan (on)",
  "缩小": "Zoom out",
  "恢复初始视图": "Reset view",
  "图片缩放": "Image zoom",
  "密度类型": "Density type",
  "等值面数值": "Isosurface value",
  "调节等值面": "Adjust isosurface",
  "透明度数值": "Opacity value",
  "调节透明度": "Adjust opacity",
  "第一帧": "First frame",
  "上一帧": "Previous frame",
  "下一帧": "Next frame",
  "最后一帧": "Last frame",
  "播放速度": "Playback speed",
  "清除选中": "Clear selection",
  "测量模式": "Measure mode",
  "测量模式（已开启）": "Measure mode (on)",
  "原子样式": "Atom style",
  "样式设置": "Style settings",
  "坐标轴设置": "Axis settings",
  "等值面设置": "Isosurface settings",
  "等值面": "Isosurface",
  "正值": "Positive",
  "负值": "Negative",
  "选择颜色": "Choose color",
  "色相": "Hue",
  "色相环": "Color wheel",
  "屏幕取色": "Screen color picker",
  "当前浏览器不支持屏幕取色": "Screen color picker is not supported in this browser",
  "更多设置": "More options",
  "颜色模式": "Color mode",
  "正值颜色": "Positive color",
  "负值颜色": "Negative color",
  "键与雾": "Bond & fog",
  "外观": "Appearance",
  "显示原子": "Show atoms",
  "键": "Bonds",
  "显示键": "Show bonds",
  "晶格": "Lattice",
  "晶格线宽": "Lattice line width",
  "晶格样式": "Lattice style",
  "晶格颜色": "Lattice color",
  "范围": "Range",
  "晶胞": "Cell",
  "坐标轴": "Axes",
  "轴颜色": "Axis colors",
  "深度雾": "Depth cue",
  "晶胞半径": "Cell radius",
  "晶胞虚线": "Cell dashed",
  "晶胞样式": "Cell style",
  "显示样式": "Display mode",
  "原样": "As-is",
  "内部": "Inside cell",
  "超晶胞A": "Supercell A",
  "超晶胞B": "Supercell B",
  "超晶胞C": "Supercell C",
  "超晶胞": "Supercell",
  "无": "None",
  "虚线样式": "Dash style",
  "短虚线": "Short dash",
  "标准虚线": "Standard dash",
  "长虚线": "Long dash",
  "点线": "Dotted",
  "点划线": "Dash-dot",
  "晶胞颜色": "Cell color",
  "晶胞标记": "Cell labels (O/A/B/C)",
  "晶格标记": "Lattice labels (O/A/B/C)",
  "原子大小": "Atom size",
  "原子颜色": "Atom color",
  "显示坐标轴": "Show axes",
  "轴长度": "Axis length",
  "轴半径": "Axis radius",
  "箭头比例": "Arrow ratio",
  "轴透明度": "Axis opacity",
  "X轴颜色": "X axis color",
  "Y轴颜色": "Y axis color",
  "Z轴颜色": "Z axis color",
  "调节键粗": "Adjust bond radius",
  "调节": "Adjust ",
  "滑杆": " slider",
  "调节大小": "Adjust size",
  "键粗滑杆": "Bond radius slider",
  "大小滑杆": "Size slider",
  "颜色": "Color",
  "大小": "Size",
  "键粗": "Bond radius",
  "键颜色模式": "Bond color mode",
  "键颜色": "Bond color",
  "按元素": "By element",
  "自定义": "Custom",
  "自定义旋转角度（1-360 度）": "Custom rotation angle (1-360 degrees)",
  "旋转角度须为 1-360 度": "Rotation angle must be between 1 and 360 degrees",
  "键级": "Bond order",
  "自动": "Auto",
  "0（隐藏）": "0 (hidden)",
  "1.5（虚线）": "1.5 (dashed)",
  "4（芳香）": "4 (aromatic)",
  "实线": "Solid",
  "虚线": "Dashed",
  "测量": "Measurement",
  "标注字号": "Label size",
  "标注颜色": "Label color",
  "轴标签字体": "Axis label font",
  "标签字号": "Axis label size",
  "标记字号": "Lattice label size",
  "标注字体": "Label font",
  "虚线连线": "Dashed line",
  "连线粗细": "Line width",
  "连线颜色": "Line color",
  "恢复默认": "Reset to default"
};

/* HTML 转义：文件名等不可信文本进入 innerHTML 前必须过一遍 */
function escHtml(s) {
  return String(s).replace(/[&<>"']/g, function (c) {
    return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
  });
}

/* ---- 浮窗预览：Markdown / 表格 / JSON / 媒体工具 ---- */
const QUICK_MD_EXTS = ["md", "markdown"];
const QUICK_TABLE_EXTS = ["csv", "tsv"];
const QUICK_TABLE_LIMIT = 2000;
let quickMedia = null;

function quickExt(name) {
  const s = String(name || "");
  const i = s.lastIndexOf(".");
  return i < 0 ? "" : s.slice(i + 1).toLowerCase();
}

/* ---- 文件图标（仿 Windows 资源管理器，按类型区分图标与颜色） ---- */
const FICON_EXT = {
  zip: "archive", rar: "archive", "7z": "archive", gz: "archive", bz2: "archive",
  xz: "archive", tar: "archive", tgz: "archive",
  json: "json", xml: "xml", xsd: "xml", html: "xml", htm: "xml",
  yaml: "xml", yml: "xml", toml: "xml", ini: "xml", cfg: "xml",
  md: "md", markdown: "md", rst: "md",
  csv: "table", tsv: "table", xlsx: "table", xls: "table",
  py: "script", sh: "script", bash: "script", c: "script", h: "script",
  cpp: "script", f: "script", f90: "script", js: "script",
  txt: "text", log: "text", out: "text", dat: "text"
};

const FICON_PATHS = {
  folder: '<path d="M3 6.6A1.6 1.6 0 0 1 4.6 5h3.9c.6 0 1.2.3 1.5.8l.8 1.2c.3.5.9.8 1.5.8h6.1A1.6 1.6 0 0 1 20 9.4v8A1.6 1.6 0 0 1 18.4 19H5.6A1.6 1.6 0 0 1 4 17.4z" fill="#E9A93B"/><path d="M4 10h16v7.4A1.6 1.6 0 0 1 18.4 19H5.6A1.6 1.6 0 0 1 4 17.4z" fill="#F5C65D"/>',
  // 3D 结构文件：水分子（H2O）。用叠加的圆点做出高光/阴影的立体光影效果，
  // 避免用带 id 的渐变（同一页面多个图标会共享 id 造成串色）。
  structure: '<ellipse cx="12" cy="20.2" rx="6.2" ry="1.4" fill="#5B3FA0" opacity="0.18"/>' +
    '<path d="M9.4 10.5 7.2 8.3M14.6 10.5 16.8 8.3" stroke="#B9C4D6" stroke-width="2.3" stroke-linecap="round"/>' +
    '<circle cx="12" cy="14.2" r="5.7" fill="#A81E17"/>' +
    '<circle cx="11.1" cy="13.1" r="4.7" fill="#E84234"/>' +
    '<circle cx="9.9" cy="11.7" r="2.2" fill="#FF9A8C" opacity="0.9"/>' +
    '<circle cx="9.3" cy="11" r="0.95" fill="#FFFFFF" opacity="0.92"/>' +
    '<circle cx="5.6" cy="6.6" r="3.3" fill="#94A0B1"/>' +
    '<circle cx="5.2" cy="6.1" r="2.6" fill="#F3F6FB"/>' +
    '<circle cx="4.5" cy="5.4" r="0.95" fill="#FFFFFF" opacity="0.95"/>' +
    '<circle cx="18.4" cy="6.6" r="3.3" fill="#94A0B1"/>' +
    '<circle cx="18" cy="6.1" r="2.6" fill="#F3F6FB"/>' +
    '<circle cx="17.3" cy="5.4" r="0.95" fill="#FFFFFF" opacity="0.95"/>',
  pdf: '<path d="M6 3h8l4 4v14H6z" fill="#FDEDEA" stroke="#E0553D" stroke-width="1.5" stroke-linejoin="round"/><path d="M14 3v4h4" fill="none" stroke="#E0553D" stroke-width="1.5" stroke-linejoin="round"/><text x="12" y="16" text-anchor="middle" font-size="6.4" font-weight="700" fill="#E0553D">PDF</text>',
  image: '<rect x="3.5" y="4.5" width="17" height="15" rx="2" fill="#E7F5EF" stroke="#2E9E6B" stroke-width="1.5"/><circle cx="9" cy="9.5" r="1.8" fill="#2E9E6B"/><path d="m4.5 17.5 5-5 3.5 3.5 3-3 4 4" fill="none" stroke="#2E9E6B" stroke-width="1.6" stroke-linejoin="round"/>',
  audio: '<path d="M9 17V6.8l9-2V15" fill="none" stroke="#A855C7" stroke-width="1.7" stroke-linejoin="round"/><circle cx="6.5" cy="17.2" r="2.5" fill="#A855C7"/><circle cx="15.5" cy="15.2" r="2.5" fill="#A855C7"/>',
  video: '<rect x="3" y="5" width="18" height="14" rx="2.5" fill="#F6EAF9" stroke="#A855C7" stroke-width="1.5"/><path d="m10 9.2 5 2.8-5 2.8z" fill="#A855C7"/>',
  md: '<path d="M5.5 3h9l4 4v14h-13z" fill="#EAF0FE" stroke="#3B57D1" stroke-width="1.5" stroke-linejoin="round"/><path d="M14.5 3v4h4" fill="none" stroke="#3B57D1" stroke-width="1.5" stroke-linejoin="round"/><text x="12" y="16.5" text-anchor="middle" font-size="7" font-weight="800" fill="#3B57D1">M</text>',
  table: '<rect x="3.5" y="4.5" width="17" height="15" rx="1.5" fill="#E7F5EF" stroke="#2E9E6B" stroke-width="1.5"/><path d="M3.5 9.5h17M3.5 14.5h17M9.5 4.5v15M15 4.5v15" stroke="#2E9E6B" stroke-width="1.2"/>',
  json: '<text x="12" y="17" text-anchor="middle" font-size="13" font-weight="700" fill="#E08A2E" font-family="monospace">{}</text>',
  xml: '<path d="m9 8-4 4 4 4M15 8l4 4-4 4" fill="none" stroke="#E08A2E" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>',
  script: '<rect x="3" y="4" width="18" height="16" rx="2.5" fill="#2E3A4D"/><path d="m7 9 3 3-3 3M12.5 15h4.5" stroke="#7EE0B0" stroke-width="1.7" fill="none" stroke-linecap="round" stroke-linejoin="round"/>',
  archive: '<rect x="4.5" y="3" width="15" height="18" rx="2" fill="#FBF0DC" stroke="#B7791F" stroke-width="1.5"/><path d="M12 3v18M4.5 8.5h15" stroke="#B7791F" stroke-width="1.3"/>',
  text: '<path d="M6 3h8l4 4v14H6z" fill="#EAF0FE" stroke="#5B7C99" stroke-width="1.5" stroke-linejoin="round"/><path d="M14 3v4h4" fill="none" stroke="#5B7C99" stroke-width="1.5"/><path d="M9 12h6M9 15h6M9 18h4" stroke="#5B7C99" stroke-width="1.3" stroke-linecap="round"/>',
  file: '<path d="M6 3h8l4 4v14H6z" fill="#EEF1F5" stroke="#8A97A8" stroke-width="1.5" stroke-linejoin="round"/><path d="M14 3v4h4" fill="none" stroke="#8A97A8" stroke-width="1.5"/>'
};

function fileIconSvg(entry) {
  let type;
  if (entry.dir) type = "folder";
  else if (entry.kind === "structure") type = "structure";
  else if (entry.kind === "pdf") type = "pdf";
  else if (entry.kind === "image") type = "image";
  else if (entry.kind === "media") type = entry.mediaType === "audio" ? "audio" : "video";
  else {
    const ext = quickExt(entry.name);
    type = FICON_EXT[ext] || (entry.kind === "largeText" ? "text" : "file");
  }
  let svg = '<svg class="ficon" viewBox="0 0 24 24" aria-hidden="true">' +
    (FICON_PATHS[type] || FICON_PATHS.file);
  if (entry.symlink) {
    // 仿 Windows 快捷方式：图标右下角叠加蓝色小箭头。
    svg += '<path d="M15 13h3.2l1.8-2.4V15h2.5l-2.8 3h-3.1l1.6-2z" fill="#3355d1" stroke="#fff" stroke-width="0.6" stroke-linejoin="round"/>';
  }
  return svg + '</svg>';
}

function codeTextLabel(name) {
  const ext = quickExt(name);
  if (ext === "json") return "JSON";
  if (ext === "xml") return "XML";
  if (ext === "xsd") return "XSD";
  return tx("大文本");
}

function quickDockTag(data) {
  if (data.kind === "pdf") return tx("PDF");
  if (data.kind === "media") return tx(data.mediaType === "audio" ? "音频" : "视频");
  if (data.kind === "image") return tx("图片");
  if (data.kind === "largeText") return codeTextLabel(data.name);
  if (data.kind === "hex") return tx("十六进制");
  const ext = quickExt(data.name);
  if (QUICK_MD_EXTS.indexOf(ext) >= 0) return tx("Markdown");
  if (QUICK_TABLE_EXTS.indexOf(ext) >= 0) return tx("表格");
  if (ext === "json") return "JSON";
  if (ext === "xml") return "XML";
  if (ext === "xsd") return "XSD";
  return tx("文本");
}

/* ---- Markdown 内联渲染：实体解码 / 行内 HTML 白名单 / 图片 / 链接 ---- */

/* 常用 HTML 实体：源文件里直接写 &rarr; 这类实体时应显示为对应字符 */
const MD_ENTITIES = {
  amp: "&", lt: "<", gt: ">", quot: "\"", apos: "'", nbsp: "\u00a0",
  copy: "©", reg: "®", trade: "™", hellip: "…",
  mdash: "—", ndash: "–", lsquo: "‘", rsquo: "’",
  ldquo: "“", rdquo: "”", bull: "•", middot: "·",
  times: "×", divide: "÷", plusmn: "±", frac12: "½",
  frac14: "¼", frac34: "¾", deg: "°", laquo: "«",
  raquo: "»", larr: "←", uarr: "↑", rarr: "→",
  darr: "↓", harr: "↔", ne: "≠", le: "≤", ge: "≥",
  asymp: "≈", infin: "∞", sum: "∑", prod: "∏",
  radic: "√", int: "∫", part: "∂", forall: "∀",
  exist: "∃", empty: "∅", nabla: "∇", isin: "∈",
  notin: "∉", ni: "∋", sub: "⊂", sup: "⊃",
  sube: "⊆", supe: "⊇", oplus: "⊕", otimes: "⊗",
  perp: "⊥", sdot: "⋅", alpha: "α", beta: "β",
  gamma: "γ", delta: "δ", epsilon: "ε", zeta: "ζ",
  eta: "η", theta: "θ", iota: "ι", kappa: "κ",
  lambda: "λ", mu: "μ", nu: "ν", xi: "ξ",
  omicron: "ο", pi: "π", rho: "ρ", sigma: "σ",
  tau: "τ", upsilon: "υ", phi: "φ", chi: "χ",
  psi: "ψ", omega: "ω", Alpha: "Α", Beta: "Β",
  Gamma: "Γ", Delta: "Δ", Epsilon: "Ε", Zeta: "Ζ",
  Eta: "Η", Theta: "Θ", Iota: "Ι", Kappa: "Κ",
  Lambda: "Λ", Mu: "Μ", Nu: "Ν", Xi: "Ξ",
  Omicron: "Ο", Pi: "Π", Rho: "Ρ", Sigma: "Σ",
  Tau: "Τ", Upsilon: "Υ", Phi: "Φ", Chi: "Χ",
  Psi: "Ψ", Omega: "Ω", micro: "µ", para: "¶",
  sect: "§", dagger: "†", Dagger: "‡", permil: "‰",
  prime: "′", Prime: "″", euro: "€", pound: "£",
  yen: "¥", cent: "¢", lceil: "⌈", rceil: "⌉",
  lfloor: "⌊", rfloor: "⌋", check: "✓", cross: "✗",
  star: "★", hearts: "♥", diams: "♦", clubs: "♣",
  spades: "♠", ensp: "\u2002", emsp: "\u2003", thinsp: "\u2009",
  zwnj: "\u200c", zwj: "\u200d", shy: "\u00ad"
};

/* 解码 HTML 实体：&rarr; / &#8594; / &#x2192;（少数实体允许省略分号） */
function mdDecodeEntities(s) {
  return String(s == null ? "" : s).replace(
    /&(#[0-9]{1,7}|#[xX][0-9a-fA-F]{1,6}|[a-zA-Z][a-zA-Z0-9]{1,31});?/g,
    function (m, body) {
      if (body.charAt(0) === "#") {
        const hex = body.charAt(1) === "x" || body.charAt(1) === "X";
        const code = parseInt(hex ? body.slice(2) : body.slice(1), hex ? 16 : 10);
        if (!isFinite(code) || code < 0x20 || code > 0x10ffff) return m;
        try { return String.fromCodePoint(code); } catch (e) { return m; }
      }
      const v = MD_ENTITIES[body];
      return v === undefined ? m : v;
    });
}

/* 行内 HTML 白名单：只放行安全排版标签（值为允许保留的属性名），其余按文本转义 */
const MD_INLINE_TAGS = {
  b: "", i: "", em: "", strong: "", u: "", s: "", strike: "", del: "", ins: "",
  sub: "", sup: "", code: "", kbd: "", samp: "", var: "", mark: "", small: "",
  big: "", br: "", span: "class", a: "href,title", abbr: "title", cite: "",
  q: "", time: ""
};

/* 链接/图片地址白名单：拒绝 javascript: 等危险协议，其余按相对路径处理 */
function mdSafeUrl(u) {
  const s = String(u == null ? "" : u).trim();
  if (!s) return null;
  if (/^(https?:\/\/|mailto:|tel:|ftp:\/\/)/i.test(s)) return s;
  if (/^[a-zA-Z][a-zA-Z0-9+.-]*:/.test(s)) return null;   // 其它带协议的地址一律拒绝
  return s;                                                 // 相对路径 / 锚点 / 站内绝对路径
}

/* 清洗单个行内 HTML 标签：非白名单标签返回 null（调用方按文本转义） */
function mdSafeTag(raw) {
  const m = /^<(\/?)([a-zA-Z][a-zA-Z0-9]*)((?:\s[^<>]*?)?)(\/?)>$/.exec(raw);
  if (!m) return null;
  const name = m[2].toLowerCase();
  if (!Object.prototype.hasOwnProperty.call(MD_INLINE_TAGS, name)) return null;
  const allow = MD_INLINE_TAGS[name] ? MD_INLINE_TAGS[name].split(",") : [];
  const attrs = [];
  const used = {};
  const re = /([a-zA-Z][a-zA-Z0-9-]*)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+))/g;
  let am;
  while ((am = re.exec(m[3] || "")) !== null) {
    const an = am[1].toLowerCase();
    if (allow.indexOf(an) < 0 || used[an]) continue;
    let val = am[2] !== undefined ? am[2] : (am[3] !== undefined ? am[3] : (am[4] || ""));
    if (an === "href") {
      const u = mdSafeUrl(val);
      if (!u) continue;
      val = u;
    }
    used[an] = 1;
    attrs.push(an + '="' + escHtml(val) + '"');
  }
  if (name === "a" && m[1] !== "/") attrs.push('target="_blank"', 'rel="noopener noreferrer"');
  return "<" + (m[1] === "/" ? "/" : "") + name +
    (attrs.length ? " " + attrs.join(" ") : "") + (m[4] ? "/" : "") + ">";
}

function mdInline(s) {
  const src = String(s == null ? "" : s);
  const holes = [];
  function stash(html) { holes.push(html); return "\u0000" + (holes.length - 1) + "\u0000"; }

  // 1) 先解码 HTML 实体：&rarr; / &#8594; / &#x2192;
  let t = mdDecodeEntities(src);

  // 2) 行内代码：内容整体转义，不再参与后续规则
  t = t.replace(/`([^`]+)`/g, function (_, c) { return stash("<code>" + escHtml(c) + "</code>"); });

  // 3) 白名单内的行内 HTML（如 <b><i>mt</i></b>），其余标签按文本转义
  t = t.replace(/<\/?[a-zA-Z][a-zA-Z0-9]*(?:\s[^<>]*?)?\/?>/g, function (m0) {
    const safe = mdSafeTag(m0);
    return safe === null ? m0 : stash(safe);
  });

  // 4) 其余文本转义（实体已解码，这里只需处理标签与引号）
  t = escHtml(t);

  // 5) 图片 ![alt](url)：必须先于链接，否则感叹号会被链接规则吃掉
  //    注意此处文本已完成转义，URL 不要再转义一次，否则 & 会变成 &amp;amp;
  t = t.replace(/!\[([^\]]*)\]\(\s*([^)\s]+)(?:\s+(?:&quot;[^&]*&quot;|"[^"]*"))?\s*\)/g,
    function (m0, alt, url) {
      const u = mdSafeUrl(url);
      if (!u) return m0;
      return '<img src="' + u + '" alt="' + alt + '" loading="lazy" referrerpolicy="no-referrer">';
    });

  // 6) 链接 [text](url)
  t = t.replace(/\[([^\]]*)\]\(\s*([^)\s]+)(?:\s+(?:&quot;[^&]*&quot;|"[^"]*"))?\s*\)/g,
    function (m0, label, url) {
      const u = mdSafeUrl(url);
      if (!u) return m0;
      // 徽章写法 [![alt](img)](link)：图片是链接的唯一内容，标记后按 PyPI/GitHub 样式显示
      let body = label;
      if (/^\s*<img\b[^>]*>\s*$/i.test(body)) {
        body = body.replace(/^(\s*<img\b)/i, '$1 class="md-badge"');
      }
      return '<a href="' + u + '" target="_blank" rel="noopener noreferrer">' + body + "</a>";
    });

  // 7) 强调
  t = t.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  t = t.replace(/__([^_]+)__/g, "<strong>$1</strong>");
  t = t.replace(/\*([^*]+)\*/g, "<em>$1</em>");
  t = t.replace(/_([^_]+)_/g, "<em>$1</em>");

  // 8) 还原占位
  return t.replace(/\u0000(\d+)\u0000/g, function (_, i) {
    const v = holes[Number(i)];
    return v === undefined ? "" : v;
  });
}

function splitMdRow(line) {
  let s = String(line || "").trim();
  if (s.charAt(0) === "|") s = s.slice(1);
  if (s.charAt(s.length - 1) === "|" && !/\\\|$/.test(s)) s = s.slice(0, -1);
  const cells = [];
  let cur = "", escaped = false;
  for (let i = 0; i < s.length; i++) {
    const c = s[i];
    if (escaped) {
      if (c === "|") cur += "|";
      else cur += "\\" + c;
      escaped = false;
      continue;
    }
    if (c === "\\") { escaped = true; continue; }
    if (c === "|") { cells.push(cur.trim()); cur = ""; continue; }
    cur += c;
  }
  if (escaped) cur += "\\";
  cells.push(cur.trim());
  return cells;
}

function isMdTableSep(line) {
  if (String(line || "").indexOf("|") < 0) return false;
  const cells = splitMdRow(line);
  return cells.length > 0 && cells.every(function (c) { return /^:?-{3,}:?$/.test(c); });
}

function renderMarkdown(text) {
  const lines = String(text || "").replace(/\r\n?/g, "\n").split("\n");
  const out = [];
  let list = "";
  let code = false;
  // 段落缓冲：连续的非空普通行合并为同一段（与 GitHub / PyPI 一致），
  // 这样徽章一类的行内图片才能并排显示，而不是各占一行。
  let para = null;
  function closeList() {
    if (list) { out.push("</" + list + ">"); list = ""; }
  }
  function closePara() {
    if (para) { out.push("<p>" + para.join("\n") + "</p>"); para = null; }
  }
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (/^\s*```/.test(line)) {
      closePara();
      closeList();
      if (code) { out.push("</code></pre>"); code = false; }
      else { out.push("<pre><code>"); code = true; }
      continue;
    }
    if (code) { out.push(escHtml(line) + "\n"); continue; }
    if (!line.trim()) { closePara(); closeList(); continue; }
    // Markdown 表格：表头行 + | --- | 分隔行 + 若干数据行。
    if (line.indexOf("|") >= 0 && i + 1 < lines.length && isMdTableSep(lines[i + 1])) {
      closePara();
      closeList();
      const heads = splitMdRow(line);
      out.push("<table><thead><tr>");
      heads.forEach(function (h) { out.push("<th>" + mdInline(h) + "</th>"); });
      out.push("</tr></thead><tbody>");
      i++;  // 跳过分隔行
      while (i + 1 < lines.length && lines[i + 1].indexOf("|") >= 0 && lines[i + 1].trim()) {
        i++;
        const cells = splitMdRow(lines[i]);
        out.push("<tr>");
        heads.forEach(function (_, j) { out.push("<td>" + mdInline(cells[j] || "") + "</td>"); });
        out.push("</tr>");
      }
      out.push("</tbody></table>");
      continue;
    }
    // 主题分隔线：整行的 *** / --- / ___
    if (/^\s{0,3}(?:(?:\*\s*){3,}|(?:-\s*){3,}|(?:_\s*){3,})$/.test(line)) {
      closePara();
      closeList();
      out.push("<hr>");
      continue;
    }
    const h = line.match(/^(#{1,6})\s+(.*)$/);
    if (h) {
      closePara();
      closeList();
      const n = h[1].length;
      out.push("<h" + n + ">" + mdInline(h[2]) + "</h" + n + ">");
      continue;
    }
    const ul = line.match(/^\s*[-*+]\s+(.*)$/);
    if (ul) {
      closePara();
      if (list !== "ul") { closeList(); out.push("<ul>"); list = "ul"; }
      out.push("<li>" + mdInline(ul[1]) + "</li>");
      continue;
    }
    const ol = line.match(/^\s*\d+\.\s+(.*)$/);
    if (ol) {
      closePara();
      if (list !== "ol") { closeList(); out.push("<ol>"); list = "ol"; }
      out.push("<li>" + mdInline(ol[1]) + "</li>");
      continue;
    }
    const q = line.match(/^\s*>\s?(.*)$/);
    if (q) { closePara(); closeList(); out.push("<blockquote>" + mdInline(q[1]) + "</blockquote>"); continue; }
    // 普通段落行：连续行累积到同一段，行间以换行符连接（渲染为行内空格）。
    closeList();
    (para = para || []).push(mdInline(line));
  }
  closePara();
  closeList();
  if (code) out.push("</code></pre>");
  return out.join("");
}

function parseDelimited(text, delim) {
  const s = String(text || "").replace(/\r\n?/g, "\n");
  const rows = [];
  let row = [], cell = "", quoted = false;
  for (let i = 0; i < s.length; i++) {
    const c = s[i];
    if (quoted) {
      if (c === '"') {
        if (s[i + 1] === '"') { cell += '"'; i++; }
        else quoted = false;
      } else cell += c;
      continue;
    }
    if (c === '"') { quoted = true; continue; }
    if (c === delim) { row.push(cell); cell = ""; continue; }
    if (c === "\n") { row.push(cell); rows.push(row); row = []; cell = ""; continue; }
    cell += c;
  }
  if (cell !== "" || row.length) { row.push(cell); rows.push(row); }
  return rows;
}

function renderDataTable(text, delim) {
  const rows = parseDelimited(text, delim);
  if (!rows.length) return '<p class="data-note">' + escHtml(tx("空表格")) + "</p>";
  const limit = Math.min(rows.length, QUICK_TABLE_LIMIT);
  const parts = ['<table class="data-table"><thead><tr>'];
  rows[0].forEach(function (cell) { parts.push("<th>" + escHtml(cell) + "</th>"); });
  parts.push("</tr></thead><tbody>");
  for (let i = 1; i < limit; i++) {
    parts.push("<tr>");
    rows[i].forEach(function (cell) { parts.push("<td>" + escHtml(cell) + "</td>"); });
    parts.push("</tr>");
  }
  parts.push("</tbody></table>");
  if (rows.length > limit) {
    parts.push('<div class="data-note">' + escHtml(tx("仅显示前 2000 行")) + "</div>");
  }
  return parts.join("");
}

function renderJsonValue(value) {
  if (value === null) return '<span class="json-null">null</span>';
  if (typeof value === "string") return '<span class="json-str">"' + escHtml(value) + '"</span>';
  if (typeof value === "number") return '<span class="json-num">' + escHtml(String(value)) + "</span>";
  if (typeof value === "boolean") return '<span class="json-bool">' + value + "</span>";
  if (Array.isArray(value)) {
    if (!value.length) return "[]";
    let out = '<details open><summary>[' + value.length + "]</summary>";
    value.forEach(function (v, i) {
      out += "<div>" + renderJsonValue(v) + (i < value.length - 1 ? "," : "") + "</div>";
    });
    return out + "</details>";
  }
  if (typeof value === "object") {
    const keys = Object.keys(value);
    if (!keys.length) return "{}";
    let out = '<details open><summary>{' + keys.length + "}</summary>";
    keys.forEach(function (k, i) {
      out += '<div><span class="json-key">"' + escHtml(k) + '":</span> ' +
        renderJsonValue(value[k]) + (i < keys.length - 1 ? "," : "") + "</div>";
    });
    return out + "</details>";
  }
  return escHtml(String(value));
}

function renderJsonTree(text) {
  try {
    return '<div class="json-view">' + renderJsonValue(JSON.parse(text)) + "</div>";
  } catch (err) {
    return '<pre class="json-view">' + escHtml(text) + "</pre>";
  }
}

/* XML 只读文本：逐段转义后着色，不执行任何标记，也不提供编辑入口。 */
function xmlHighlight(src) {
  const text = String(src || "");
  const re = /(<!--[\s\S]*?-->)|(<\?[\s\S]*?\?>)|(<!\[CDATA\[[\s\S]*?\]\]>)|(<\/?)([A-Za-z_][\w:.\-]*)([^<>]*?)(\/?>)/g;
  let out = "", last = 0, m;
  while ((m = re.exec(text)) !== null) {
    out += escHtml(text.slice(last, m.index));
    if (m[1]) out += '<span class="xml-comment">' + escHtml(m[1]) + "</span>";
    else if (m[2]) out += '<span class="xml-decl">' + escHtml(m[2]) + "</span>";
    else if (m[3]) out += '<span class="xml-cdata">' + escHtml(m[3]) + "</span>";
    else {
      const attrs = escHtml(m[6] || "").replace(/([A-Za-z_][\w:.\-]*)(?==)/g,
        '<span class="xml-attr">$1</span>');
      out += '<span class="xml-punc">' + escHtml(m[4]) + '</span>' +
             '<span class="xml-tag">' + escHtml(m[5]) + "</span>" + attrs +
             '<span class="xml-punc">' + escHtml(m[7]) + "</span>";
    }
    last = re.lastIndex;
  }
  out += escHtml(text.slice(last));
  return out;
}

function renderXmlText(text) {
  return '<pre class="json-view xml-view">' + xmlHighlight(text) + "</pre>";
}

function mediaTime(sec) {
  if (!isFinite(sec) || sec < 0) return "0:00";
  const m = Math.floor(sec / 60);
  const s = Math.floor(sec % 60);
  return m + ":" + String(s).padStart(2, "0");
}

function setMediaPlayIcon(playing) {
  const icon = $("mediaPlayIcon");
  if (icon) icon.innerHTML = playing
    ? '<path d="M7 5h4v14H7zM13 5h4v14h-4z"/>'
    : '<path d="M7 5l12 7-12 7z"/>';
  const btn = $("mediaPlay");
  if (btn) {
    btn.title = tx(playing ? "暂停" : "播放");
    btn.setAttribute("aria-label", btn.title);
  }
}

function setMediaMuteIcon(muted) {
  const icon = $("mediaMuteIcon");
  if (icon) icon.innerHTML = muted
    ? '<path d="M4 9v6h4l5 4V5L8 9H4M17 9l4 6M21 9l-4 6"/>'
    : '<path d="M4 9v6h4l5 4V5L8 9H4M17 8a5 5 0 0 1 0 8M19.5 5.5a8.5 8.5 0 0 1 0 13"/>';
  const btn = $("mediaMute");
  if (btn) {
    btn.title = tx(muted ? "取消静音" : "静音");
    btn.setAttribute("aria-label", btn.title);
    btn.setAttribute("aria-pressed", muted ? "true" : "false");
  }
}

function resetQuickMedia() {
  $("quickPlayer").classList.add("hidden");
  if (quickMedia) {
    try { quickMedia.pause(); quickMedia.removeAttribute("src"); quickMedia.load(); } catch (err) { /* 忽略 */ }
    quickMedia = null;
  }
  if ($("mediaSpeedBtn")) {
    $("mediaSpeedBtn").textContent = "1× ▲";
    setDDItem("mediaSpeedMenu", "1");
  }
  setMediaMuteIcon(false);
}

function bindQuickMedia(media) {
  const range = $("mediaRange");
  const count = $("mediaCount");
  range.value = "0";
  range.max = "0";
  count.textContent = "0:00 / 0:00";
  setMediaPlayIcon(false);
  media.addEventListener("loadedmetadata", function () {
    range.max = String(isFinite(media.duration) ? media.duration : 0);
    range.value = String(media.currentTime || 0);
    count.textContent = mediaTime(media.currentTime) + " / " + mediaTime(media.duration);
  });
  media.addEventListener("timeupdate", function () {
    range.value = String(media.currentTime || 0);
    count.textContent = mediaTime(media.currentTime) + " / " + mediaTime(media.duration);
  });
  media.addEventListener("play", function () { setMediaPlayIcon(true); });
  media.addEventListener("pause", function () { setMediaPlayIcon(false); });
  media.addEventListener("ended", function () { setMediaPlayIcon(false); });
  media.addEventListener("volumechange", function () { setMediaMuteIcon(media.muted); });
}

/* 动态文案：先精确匹配，再按最长前缀匹配（用于“已保存 ”+文件名这类拼接） */
function tx(s) {
  if (!IS_EN || !s) return s;
  if (Object.prototype.hasOwnProperty.call(I18N, s)) return I18N[s];
  let best = "";
  for (const key in I18N) {
    if (s.indexOf(key) === 0 && key.length > best.length) best = key;
  }
  return best ? I18N[best] + s.slice(best.length) : s;
}

// 语言按钮宽度跟随侧栏 McTa 动画字符，略宽 10px；下拉项继承同一宽度。
(function syncLangWidth() {
  function apply() {
    const logo = document.querySelector(".brand .logo");
    const wrap = document.getElementById("langWrap");
    if (!logo || !wrap || !logo.offsetWidth) return;
    wrap.style.setProperty("--lang-btn-w", (Math.ceil(logo.offsetWidth) + 10) + "px");
  }
  window.__mctaSyncLangWidth = apply;
  apply();
  window.addEventListener("resize", apply);
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(apply);
})();

(function initLangSwitch() {
  const btn = document.getElementById("langToggle");
  if (!btn) return;
  const label = btn.querySelector(".lang-name");
  const menu = document.getElementById("langMenu");
  const item = document.getElementById("langMenuItem");
  const next = LANG === "en" ? "zh" : "en";
  // 按钮显示当前语言，菜单只列出可切换到的另一种语言。
  if (label) label.textContent = LANG === "en" ? "English" : "中文";
  if (item) item.textContent = next === "en" ? "English" : "中文";
  btn.setAttribute("lang", LANG === "en" ? "en" : "zh-CN");
  btn.title = next === "en" ? "Switch to English" : "切换到中文";
  btn.setAttribute("aria-label", btn.title);
  function go() {
    try { localStorage.setItem("mcta-lang", next); } catch (e) { /* 隐私模式忽略 */ }
    const url = new URL(location.href);
    url.searchParams.set("lang", next);
    location.href = url.toString();
  }
  btn.onclick = function () {
    if (menu) menu.classList.toggle("open");
    btn.setAttribute("aria-expanded", menu && menu.classList.contains("open") ? "true" : "false");
  };
  if (item) item.onclick = function (ev) { ev.stopPropagation(); go(); };
  document.addEventListener("click", function (ev) {
    if (!menu || !btn) return;
    if (menu.contains(ev.target) || btn.contains(ev.target)) return;
    menu.classList.remove("open");
    btn.setAttribute("aria-expanded", "false");
  });
})();

(function applyLang() {
  if (!IS_EN) return;
  document.documentElement.lang = "en";
  document.title = tx(document.title);
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, null);
  let node;
  while ((node = walker.nextNode())) {
    const parent = node.parentNode;
    if (!parent || parent.nodeName === "SCRIPT" || parent.nodeName === "STYLE") continue;
    if (parent.closest && parent.closest(".lang-wrap")) continue;
    const raw = node.nodeValue;
    const key = raw ? raw.trim() : "";
    if (!key || !Object.prototype.hasOwnProperty.call(I18N, key)) continue;
    node.nodeValue = I18N[key];
  }
  ["title", "aria-label", "placeholder", "alt"].forEach(function (attr) {
    document.querySelectorAll("[" + attr + "]").forEach(function (el) {
      // 语言按钮的提示由 initLangSwitch 精确控制，不参与自动翻译，
      // 避免英文态下把“切换到中文”误替换为 “Switch to English”。
      if (el.id === "langToggle") return;
      const v = el.getAttribute(attr);
      if (v && Object.prototype.hasOwnProperty.call(I18N, v)) el.setAttribute(attr, I18N[v]);
    });
  });
})();

// 每个浏览器窗口持有独立的会话 ID，后端按它分配独立的终端进程与 cwd。
// window.name 在同一次页面加载（含刷新）中保持，新窗口/新标签则为空 → 新会话。
function mctaSessionId() {
  let sid = "";
  try {
    const named = String(window.name || "");
    if (named.indexOf("mcta-") === 0) sid = named.slice(5);
    if (!sid) sid = sessionStorage.getItem("mcta-sid") || "";
  } catch (err) { /* 隐私模式忽略 */ }
  const valid = function (v) { return /^[A-Za-z0-9_-]{1,64}$/.test(v || ""); };
  if (!valid(sid)) {
    try { sid = crypto.randomUUID(); } catch (err) { sid = ""; }
    if (!valid(sid)) {
      sid = "s" + Date.now().toString(36) + Math.random().toString(36).slice(2);
    }
  }
  try {
    window.name = "mcta-" + sid;
    sessionStorage.setItem("mcta-sid", sid);
  } catch (err) { /* 隐私模式忽略 */ }
  return sid;
}
const SESSION_ID = mctaSessionId();

const state = { root: "", cwd: "", viewing: null, user: null, term: null, es: null, cwdTimer: null, lastCwd: null, signature: "", watchTimer: null, selected: new Set() };
// 每个结构/轨迹/密度窗口独立持有自己的 viewer 与状态。
function freshMolCtx() {
  return { viewer: null, frames: 0, index: 0, timer: null, playDir: 0, home: null,
           baseName: "", volume: null, isoShape: null, isoNegShape: null, volumeGroups: null,
           ortho: true, saveJob: null, cell: null, cellOrigin: { x: 0, y: 0, z: 0 },
           cellLines: [], cellLabels: [], cellCopies: [], structureModel: null,
           pickAtoms: [], pickBonds: [], measureLines: [], measureLabels: [], bondHighlightLines: [], styleAtom: null,
           atomStyles: {}, bondStyles: {}, bondBaseOrders: {}, bondPickShapes: [], archive: null, sourcePath: "",
           sourceFrames: null, pickedCellRepeat: [1, 1, 1],
           pickMode: "atom", styleAtom: null, styleBond: null, viewDirtyArmed: false,
           measureMode: false, leftPan: false, longPressHandled: false, longPressClickGuard: false,
           selectMode: false, selectedAtoms: [], selectShapes: [], selectStyles: {},
           atomEdits: {}, atomDeleted: {}, atomAdditions: [], atomElementChanges: {},
           atomFixed: {}, fixedLabels: [], fixDirty: false,
           atomHistory: { undo: [], redo: [] }, historySuspend: false,
           atomPanel: null, atomPanelSel: null, atomPanelZ: 30 };
}
let MC = freshMolCtx();
// 结构加载：新请求先取消旧请求；序号用于丢弃过期响应，避免切换文件后被旧响应覆盖。
let molLoadSeq = 0;
let molLoadAbort = null;
function cancelMolLoad() {
  molLoadSeq += 1;
  if (molLoadAbort) {
    try { molLoadAbort.abort(); } catch (e) { /* 忽略 */ }
    molLoadAbort = null;
  }
}
const MOL_BASE_MS = 220;  // 1× 速度下每帧间隔
const MOL_BOND_RADIUS = 0.06;  // 默认键半径（Å），空白处右键“样式设置”可调整
let molBondRadius = MOL_BOND_RADIUS;
// 全局键颜色：空字符串表示按元素着色；非空则覆盖所有未单独设置的键。
let molBondColor = "";
// 全局键级：molBondOrderOverride=false 表示“自动”（按元素与连接原子数推断）；
// true 时使用 molBondOrder：0 隐藏、1 单键、1.5 虚线、2/3 多重键、4 芳香键。
// 改动全局键级会清掉逐键覆盖。
let molBondOrder = 1;
let molBondOrderOverride = false;
// 全局原子样式：0 / 空串表示按元素默认；非 0 / 非空表示覆盖所有原子。
// 与全局键设置一致，改动全局原子样式会清掉逐原子覆盖。
let molAtomRadius = 0;
let molAtomColor = "";
// 页面初始化阶段就要给样式滑杆取默认值，此时元素色/半径表尚未声明，先用常量。
const MOL_DEFAULT_ATOM_RADIUS = 0.36;
const MOL_DEFAULT_ATOM_COLOR = "#9aa4b2";
// 原子/键整体显示开关（“样式设置 → 外观 / 键”），关闭时对应几何整体隐藏。
let molAtomsVisible = true, molBondsVisible = true;
const MOL_BOND_DASH_LENGTH = 0.12;
const MOL_BOND_GAP_LENGTH = 0.18;
let activeMask = null;
let maskSeq = 0;
const $ = function (id) {
  if (activeMask) {
    if (activeMask.id === id || activeMask.dataset.baseId === id) return activeMask;
    const scoped = activeMask.querySelector("#" + id);
    if (scoped) return scoped;
  }
  return document.getElementById(id);
};

// 浮窗层级：后显示或被选中的窗口置顶，不改变其它窗口的位置和大小。
// 最小化停靠图标使用独立的高位层级段：高于普通浮窗/菜单/提示，低于确认对话框遮罩(10000)。
let floatZ = 30;
const MIN_DOCK_Z = 9000;
let minDockZCount = MIN_DOCK_Z;
function bringFloatToFront(el) {
  if (!el) return;
  const isMin = el.classList.contains("win-min")
    || !!(el.querySelector && el.querySelector(".win-min"));
  if (isMin) { el.style.zIndex = String(++minDockZCount); return; }
  if (floatZ >= MIN_DOCK_Z - 2) floatZ = 30; // 普通层级接近停靠层时回卷，避免盖住最小化图标
  el.style.zIndex = String(++floatZ);
}

/* ---- 浮窗最小化停靠：主体隐藏、只留顶栏，停靠页面下方从左到右排列 ---- */
// 记录最小化顺序，终端浮窗与文件浮窗共用一条停靠栏。
const minDock = [];
// 标题变化会改变图标宽度，尺寸变化后重排，避免相邻图标重叠。
const minResizeObserver = (typeof ResizeObserver !== "undefined")
  ? new ResizeObserver(function () { requestAnimationFrame(layoutMinDock); }) : null;
// 兜底巡检：标题/尺寸被外部逻辑改写后也能在下一拍收敛，避免图标残留重叠或完整标题。
let minDockTick = null;
function startDockTick() {
  if (minDockTick !== null) return;
  minDockTick = setInterval(function () {
    if (!minDock.length) { clearInterval(minDockTick); minDockTick = null; return; }
    ensureDockTitles();
    layoutMinDock();
  }, 400);
}
function minDockAdd(el) {
  if (el && minDock.indexOf(el) < 0) {
    minDock.push(el);
    if (minResizeObserver) minResizeObserver.observe(el);
    startDockTick();
  }
}
function minDockRemove(el) {
  const i = minDock.indexOf(el);
  if (i >= 0) {
    minDock.splice(i, 1);
    if (minResizeObserver && minResizeObserver.unobserve) minResizeObserver.unobserve(el);
    // 清除停靠时的 !important 几何，后续 applyFree/resetFree/floatAt 才能重新定位。
    if (el && el.style) { el.style.removeProperty("left"); el.style.removeProperty("top"); }
    if (!minDock.length && minDockTick !== null) { clearInterval(minDockTick); minDockTick = null; }
  }
}
// 从打开记录或标题中提取纯文件名，避免停靠态残留大小/修改日期等信息。
function dockFileName(mask, h2) {
  const text = String(h2 ? h2.textContent : "");
  const key = String((mask && mask.dataset.openKey) || "");
  const m = /^(?:view|rename):(.+)$/.exec(key);
  if (m) {
    const name = m[1].replace(/\\/g, "/").split("/").filter(Boolean).pop();
    if (name) return name;
  }
  const parts = text.split(" · ");
  return (parts.length > 1 ? parts[0] : text).trim();
}
// 标题可能被其它逻辑写回完整信息，重排前统一收敛为纯文件名。
const dockTitleObserver = (typeof MutationObserver !== "undefined")
  ? new MutationObserver(function (muts) {
      for (let i = 0; i < muts.length; i++) {
        const t = muts[i].target;
        const el = t.nodeType === 3 ? t.parentElement : t;
        if (el && el.closest && el.closest(".mol-win.win-min")) {
          ensureDockTitles();
          layoutMinDock();
          break;
        }
      }
    }) : null;
function ensureDockTitles() {
  minDock.forEach(function (el) {
    if (!el || !el.classList.contains("win-min")) return;
    const mask = el.closest(".mol-mask");
    const h2 = mask && mask.querySelector(".mol-head h2");
    if (!h2) return;
    if (dockTitleObserver) {
      dockTitleObserver.observe(h2, { childList: true, characterData: true, subtree: true });
    }
    if (mask.dataset.fullTitle === undefined) mask.dataset.fullTitle = h2.textContent;
    const name = dockFileName(mask, h2);
    const tag = String(mask.dataset.dockTag || "");
    h2.dataset.dockName = tag ? name + " · " + tag : name; // CSS 停靠态只渲染该属性，可带类型标签
    if (h2.textContent !== name) h2.textContent = name;
  });
}
// 还原文件浮窗停靠栏中被精简的标题（停靠时只留文件名）。
function restoreDockTitle(mask) {
  const h2 = mask.querySelector(".mol-head h2");
  if (mask.dataset.fullTitle !== undefined) {
    if (h2) h2.textContent = mask.dataset.fullTitle;
    delete mask.dataset.fullTitle;
  }
  if (h2) delete h2.dataset.dockName;
}
// 从最小化停靠还原文件浮窗：恢复几何/标题，清理停靠位并重排。
function restoreMaskFromMin(mask) {
  if (!mask) return false;
  const win = mask.querySelector(".mol-win");
  if (!win || !win.classList.contains("win-min")) return false;
  win.classList.remove("win-min");
  minDockRemove(win);
  restoreDockTitle(mask);
  const saved = mask.dataset.minRect;
  if (saved && typeof mask._applyFree === "function") {
    // 精确还原：minRect 里的坐标可能带 .5（小数），取整会与最小化前差半个像素。
    try { mask._applyFree(JSON.parse(saved), true); } catch (e) {}
  }
  delete mask.dataset.minRect;
  layoutMinDock();
  return true;
}
function layoutMinDock() {
  // 多个最小化图标紧贴左下角（图标间无间隙），终端固定在最左下；按实际宽度换行，不回拉造成重叠。
  ensureDockTitles();
  const ROW_H = 40, GAP = 0, EDGE = 4;
  const VW = window.innerWidth, VH = window.innerHeight;
  // 终端最小化时固定在最左下角；文件浮窗按剩余空间从左到右、自下而上逐行排列，不堆叠。
  const term = minDock.find(function (el) {
    return el && el.isConnected && el.classList.contains("win-min") && el.classList.contains("term-wrap");
  });
  const files = minDock.filter(function (el) {
    return el && el !== term && el.isConnected && el.classList.contains("win-min");
  });
  function place(el, x, row) {
    const w = Math.ceil(el.getBoundingClientRect().width || 120);
    // 用内联 !important 固定停靠几何，避免 maxed/free 等规则覆盖 left/top 造成重叠。
    el.style.setProperty("left", Math.round(Math.max(EDGE, x)) + "px", "important");
    el.style.setProperty("top", Math.round(VH - (row + 1) * ROW_H - row * GAP - EDGE) + "px", "important");
    return w;
  }
  // 终端占最底行最左
  if (term) place(term, EDGE, 0);
  let x = EDGE + (term ? Math.ceil(term.getBoundingClientRect().width || 120) + GAP : 0);
  let row = 0;
  for (let i = 0; i < files.length; i++) {
    const w = Math.ceil(files[i].getBoundingClientRect().width || 120);
    if (x > EDGE && x + w > VW - EDGE) { x = EDGE; row += 1; }
    x += place(files[i], x, row) + GAP;
  }
}
window.addEventListener("resize", layoutMinDock);
// 隐藏或移除停靠项时同步清理数组
const minDockObserver = new MutationObserver(function () {
  let changed = false;
  for (let i = minDock.length - 1; i >= 0; i--) {
    const el = minDock[i];
    if (!el.isConnected || !el.classList.contains("win-min")) { minDock.splice(i, 1); changed = true; }
  }
  if (changed) requestAnimationFrame(layoutMinDock);
});
minDockObserver.observe(document.body, { attributes: true, childList: true, subtree: true, attributeFilter: ["class"] });

// 新打开的浮窗延后一帧定位：等内容填充、hidden 移除完成后再找空位。
function queuePlaceInitial(mask) {
  requestAnimationFrame(function () {
    if (typeof mask._placeInitial === "function") mask._placeInitial();
  });
}

// 复用隐藏窗口；没有可用窗口时从原始模板克隆一个。
// openKey 非空时，同一文件已打开则直接复用并置顶，不再克隆新窗口。
// cloneNode 不复制 .on* 处理器，这里按元素顺序补回去。
function acquireMask(baseId, openKey) {
  const all = document.querySelectorAll('.mol-mask[data-base-id="' + baseId + '"]');
  if (openKey) {
    for (let i = 0; i < all.length; i++) {
      if (!all[i].classList.contains("hidden") && all[i].dataset.openKey === openKey) {
        // 已打开但被最小化：再次点击同一文件时还原，并置于显示浮窗上层。
        const restored = restoreMaskFromMin(all[i]);
        switchMask(all[i]);
        bringFloatToFront(all[i]);
        if (restored && all[i].dataset.baseId === "molView" && MC.viewer) {
          requestAnimationFrame(function () { try { MC.viewer.resize(); MC.viewer.render(); } catch (e) {} });
        }
        return all[i];
      }
    }
  }
  for (let i = 0; i < all.length; i++) {
    if (all[i].classList.contains("hidden")) {
      if (baseId === "molView") all[i]._ctx = freshMolCtx();
      all[i].dataset.openKey = openKey || "";
      switchMask(all[i]);
      bringFloatToFront(all[i]);
      queuePlaceInitial(all[i]);
      return all[i];
    }
  }
  const src = document.getElementById(baseId);
  const mask = src.cloneNode(true);
  mask.id = baseId + "-" + (++maskSeq);
  mask.dataset.openKey = openKey || "";
  document.body.appendChild(mask);
  const a = [src].concat(Array.prototype.slice.call(src.querySelectorAll("*")));
  const b = [mask].concat(Array.prototype.slice.call(mask.querySelectorAll("*")));
  for (let i = 0; i < a.length && i < b.length; i++) {
    for (const key in a[i]) {
      if (key.indexOf("on") === 0 && typeof a[i][key] === "function") b[i][key] = a[i][key];
    }
  }
  initModalFloating(mask);
  observeModal(mask);
  switchMask(mask);
  bringFloatToFront(mask);
  queuePlaceInitial(mask);
  return mask;
}

function anyViewerOpen() {
  return !!document.querySelector(".mol-mask:not(.hidden)");
}

// 点击/聚焦任一弹窗时，后续 $() 与结构状态都指向该窗口。
function switchMask(next) {
  if (activeMask && activeMask.dataset.baseId === "molView") activeMask._ctx = MC;
  activeMask = next;
  if (next && next.dataset.baseId === "molView") {
    MC = next._ctx || freshMolCtx();
    molSyncMeasureButton();
    molSyncSelectButton();
    // 多窗口各自持有独立 MC；切回时按当前窗口的画布尺寸重绘覆盖层。
    if (typeof molDrawLineOverlay === "function") molDrawLineOverlay();
    if (typeof molUpdateLabelOverlay === "function") molUpdateLabelOverlay();
  }
}
["pointerdown", "focusin"].forEach(function (evt) {
  document.addEventListener(evt, function (e) {
    const floatEl = e.target.closest && e.target.closest(".mol-mask, .term-wrap.floating, #browser.floating");
    if (!floatEl) return;
    bringFloatToFront(floatEl);
    if (floatEl.classList.contains("mol-mask")) switchMask(floatEl);
  }, true);
});

function toast(msg, err, anchor) {
  const el = $("toast");
  el.textContent = tx(msg);
  el.classList.toggle("err", !!err);
  const anchored = !!(anchor && (anchor.getBoundingClientRect || typeof anchor.clientX === "number"));
  el.classList.toggle("anchored", anchored);
  if (anchored) {
    // 警告贴着所点击的文件显示，并限制在视口内，避免被浮窗遮挡。
    let x, y;
    if (anchor.getBoundingClientRect) {
      const r = anchor.getBoundingClientRect();
      x = r.left + r.width / 2;
      y = r.top;
    } else {
      x = anchor.clientX;
      y = anchor.clientY;
    }
    const w = el.offsetWidth || 160;
    const h = el.offsetHeight || 36;
    el.style.left = Math.round(Math.max(w / 2 + 8, Math.min(window.innerWidth - w / 2 - 8, x))) + "px";
    el.style.top = Math.round(Math.max(h + 12, Math.min(window.innerHeight - 8, y - 8))) + "px";
    el.style.bottom = "auto";
  } else {
    el.style.left = "";
    el.style.top = "";
    el.style.bottom = "";
  }
  el.classList.add("show");
  clearTimeout(el._timer);
  el._timer = setTimeout(function () { el.classList.remove("show"); }, 2200);
}

function fmtSize(n) {
  if (n === null || n === undefined) return "";
  if (n < 1024) return n + " B";
  if (n < 1048576) return (n / 1024).toFixed(1) + " KB";
  if (n < 1073741824) return (n / 1048576).toFixed(1) + " MB";
  return (n / 1073741824).toFixed(2) + " GB";
}

async function api(url, opts, signal) {
  // 所有请求都带上窗口会话 ID：后端据此使用该窗口自己的终端目录做路径放行。
  // signal 用于取消长时间请求（例如切换文件时中止大结构渲染）。
  const sep = url.indexOf("?") >= 0 ? "&" : "?";
  const settings = opts ? Object.assign({}, opts) : {};
  if (signal) settings.signal = signal;
  const res = await fetch(url + sep + "sid=" + q(SESSION_ID), settings);
  let data = {};
  try { data = await res.json(); } catch (e) { /* 非 JSON */ }
  if (!res.ok) {
    const err = new Error(data.error || res.statusText);
    err.status = res.status;
    // 后端用 code 标记“只读且补写权限失败”，只有这类错误才弹另存为。
    err.code = data.code || "";
    err.retryAfter = Number(data.retry_after || res.headers.get("Retry-After") || 0) || 0;
    throw err;
  }
  return data;
}

function q(path) { return encodeURIComponent(path); }

// 图片/PDF/媒体/下载使用原生 <img>/<iframe>/window.open，不会经过 api()，
// 必须显式带上窗口会话 ID：后端按该会话的终端 cwd 判定路径，
// 不带 sid 会退回到默认终端的 cwd，路径可能解析到别处。
function withSid(url) {
  const sep = url.indexOf("?") >= 0 ? "&" : "?";
  return url + sep + "sid=" + q(SESSION_ID);
}

// 目录浮窗最小化时，路径入口不导航，只还原窗口（与点击顶栏一致）。
function crumbNavigate(path) {
  const br = $("browser");
  if (br && br.classList.contains("win-min")) {
    const head = br.querySelector(".head");
    if (head) head.click();
    return;
  }
  load(path);
}

// 面包屑右侧的输入入口：编辑态隐藏除“运行目录”外的路径按钮，图标由输入变为回车。
const CRUMB_EDIT_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16v4z"/><path d="m14 6 4 4"/></svg>';
const CRUMB_ENTER_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 10 5 14l4 4"/><path d="M5 14h9a5 5 0 0 0 5-5V6"/></svg>';
let crumbEditing = false;
let crumbEditValue = "";
let crumbsPath = null;
let crumbsRebuilding = false;

function syncCrumbEdit() {
  const box = $("crumbs");
  if (!box) return;
  box.classList.toggle("crumb-edit", crumbEditing);
  const input = box.querySelector(".crumb-path-input");
  if (input) {
    input.value = crumbEditing ? crumbEditValue : "";
    input.title = tx("输入路径后回车切换目录");
    input.setAttribute("aria-label", tx("输入路径后回车切换目录"));
  }
  const btn = box.querySelector(".crumb-path-btn");
  if (btn) {
    btn.innerHTML = crumbEditing ? CRUMB_ENTER_ICON : CRUMB_EDIT_ICON;
    const label = tx(crumbEditing ? "回车切换目录" : "输入路径");
    btn.title = label;
    btn.setAttribute("aria-label", label);
  }
}

function closeCrumbEdit() {
  crumbEditing = false;
  crumbEditValue = "";
  syncCrumbEdit();
}

function openCrumbEdit() {
  const note = $("pathNote");
  crumbEditValue = (note && note.dataset.label) || state.cwd || "";
  crumbEditing = true;
  syncCrumbEdit();
  const input = $("crumbs") && $("crumbs").querySelector(".crumb-path-input");
  if (input) { input.focus(); input.select(); }
}

function submitCrumbPath() {
  const value = crumbEditValue;
  closeCrumbEdit();
  navigateToPath(value);
}

function renderCrumbs() {
  const box = $("crumbs");
  if (!box) return;
  const hadFocus = !!(document.activeElement && document.activeElement.classList &&
    document.activeElement.classList.contains("crumb-path-input"));
  // 目录真正变化时才退出编辑态；同一目录的后台刷新不会打断输入。
  if (crumbsPath !== state.cwd) {
    crumbEditing = false;
    crumbEditValue = "";
    crumbsPath = state.cwd;
  }
  crumbsRebuilding = true;
  box.innerHTML = "";
  crumbsRebuilding = false;
  const base = document.createElement("a");
  base.className = "crumb-home";
  base.title = tx("运行目录");
  base.setAttribute("aria-label", tx("运行目录"));
  base.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 11 12 4l9 7"/><path d="M5 10v9h14v-9"/><path d="M9 19v-6h6v6"/></svg>';
  base.onclick = function () { crumbNavigate(""); };
  box.appendChild(base);
  // 远程模式下 state.cwd 是远端绝对路径；面包屑按“相对运行目录”显示，
  // 与本地启动一致：运行目录不显示逐级菜单，只保留输入路径入口。
  let crumbPath = state.cwd || "";
  const crumbBase = (state.root || "").replace(/\/+$/, "");
  if (crumbBase && crumbPath === crumbBase) {
    crumbPath = "";
  } else if (crumbBase && crumbPath.indexOf(crumbBase + "/") === 0) {
    crumbPath = crumbPath.slice(crumbBase.length + 1);
  }
  const absolute = crumbPath.charAt(0) === "/";
  const parts = crumbPath ? crumbPath.split("/").filter(function (p) { return p; }) : [];
  let acc = "";
  parts.forEach(function (part) {
    const sep = document.createElement("span");
    sep.textContent = "/";
    box.appendChild(sep);
    if (absolute) {
      acc = acc + "/" + part;
    } else {
      acc = acc ? acc + "/" + part : part;
    }
    const link = document.createElement("a");
    link.textContent = part;
    const target = acc;
    link.onclick = function () { crumbNavigate(target); };
    box.appendChild(link);
  });

  const input = document.createElement("input");
  input.type = "text";
  input.className = "crumb-path-input";
  input.spellcheck = false;
  input.autocomplete = "off";
  input.addEventListener("input", function () { crumbEditValue = input.value; });
  input.addEventListener("keydown", function (ev) {
    if (ev.key === "Enter") { ev.preventDefault(); submitCrumbPath(); }
    else if (ev.key === "Escape") { ev.preventDefault(); closeCrumbEdit(); }
  });
  input.addEventListener("blur", function () {
    if (crumbEditing && !crumbsRebuilding && document.contains(input)) closeCrumbEdit();
  });
  box.appendChild(input);

  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "crumb-path-btn";
  // 防止按钮抢焦点，避免 blur 先把输入内容还原。
  btn.addEventListener("mousedown", function (ev) { ev.preventDefault(); });
  btn.addEventListener("click", function (ev) {
    ev.stopPropagation();
    const br = $("browser");
    if (br && br.classList.contains("win-min")) {
      const head = br.querySelector(".head");
      if (head) head.click();
      return;
    }
    if (crumbEditing) submitCrumbPath(); else openCrumbEdit();
  });
  box.appendChild(btn);
  // 最小化停靠态显示当前路径纯文本（面包屑此时整体隐藏）。
  const minPath = $("crumbMinPath");
  if (minPath) minPath.textContent = state.cwd || tx("运行目录");
  syncCrumbEdit();
  if (hadFocus && crumbEditing) {
    const active = box.querySelector(".crumb-path-input");
    if (active) active.focus();
  }
}

// ---------- 文件多选、拖入上传与目录面板浮窗 ----------
function addSelectBox(host, entry) {
  const box = document.createElement("input");
  box.type = "checkbox";
  box.className = "sel";
  box.setAttribute("aria-label", entry.name);
  box.checked = state.selected.has(entry.path);
  box.addEventListener("click", function (e) { e.stopPropagation(); });
  box.addEventListener("change", function () {
    if (box.checked) state.selected.add(entry.path);
    else state.selected.delete(entry.path);
    host.classList.toggle("selected", box.checked);
    syncDownloadButton();
  });
  host.appendChild(box);
}

function syncDownloadButton() {
  const btn = $("btnDownloadSel");
  if (!btn) return;
  btn.disabled = state.selected.size === 0;
  const badge = $("downloadBadge");
  if (badge) badge.textContent = state.selected.size || "";
  const label = tx("下载选中") + (state.selected.size ? " (" + state.selected.size + ")" : "");
  btn.title = label;
  btn.setAttribute("aria-label", label);
}

async function downloadSelected() {
  const paths = Array.from(state.selected);
  if (!paths.length) return;
  try {
    const res = await fetch(withSid("/api/download"), {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ paths: paths })
    });
    if (!res.ok) {
      let data = {};
      try { data = await res.json(); } catch (e) { /* 忽略 */ }
      throw new Error(data.error || res.statusText);
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "mcta-download.zip";
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
  } catch (err) { toast(err.message, true); }
}

function initBrowserFloat() {
  const br = $("browser");
  const head = br ? br.querySelector(".head") : null;
  if (!br || !head) return;
  head.addEventListener("contextmenu", function (e) {
    e.preventDefault();
    e.stopPropagation();
    showWinTopMenu(head, e.clientX, e.clientY);
  });
  const tools = br.querySelector(".browser-tools");
  // 浮窗最小高度与侧栏终端一致（窄屏 CSS 变量会变小，取不到时回退 310）。
  function minBrowserHeight() {
    let n = 0;
    try { n = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--term-side-h")); }
    catch (err) { /* 忽略 */ }
    return Number.isFinite(n) && n > 0 ? n : 310;
  }
  const HEAD_TIP = "点击顶栏可浮动为小窗口";
  const MIN_W = 320, MIN_H = minBrowserHeight();
  let uiMode = "dock";        // 'dock' | 'float'
  let maximized = false;
  let minimized = false;
  let prevRect = null;        // 最大化前的几何
  let minRect = null;         // 最小化前的几何
  let placeholder = null;
  let drag = null;
  let resize = null;

  head.title = tx(HEAD_TIP);

  function currentRect() {
    const r = br.getBoundingClientRect();
    return { x: r.left, y: r.top, w: r.width, h: r.height };
  }

  // 与终端浮窗一致：约束顶栏上下边沿的中心点留在页面内，
  // 水平方向窗口最多移出半宽，垂直方向顶栏不得移出屏幕。
  function clampRect(r) {
    r.w = Math.min(Math.max(MIN_W, r.w || 560), Math.max(MIN_W, window.innerWidth));
    r.h = Math.min(Math.max(MIN_H, r.h || 400), Math.max(MIN_H, window.innerHeight));
    const HEAD = 44;
    r.x = Math.min(Math.max(-r.w / 2, r.x || 0), window.innerWidth - r.w / 2);
    r.y = Math.min(Math.max(0, r.y || 0), Math.max(0, window.innerHeight - HEAD));
    return r;
  }
  function applyRect(r) {
    br.style.left = Math.round(r.x) + "px";
    br.style.top = Math.round(r.y) + "px";
    br.style.width = Math.round(r.w) + "px";
    br.style.height = Math.round(r.h) + "px";
  }
  function maxRect() {
    // 最大化/分屏：四边都紧贴页面边缘，不留空隙。
    return { x: 0, y: 0, w: window.innerWidth, h: window.innerHeight };
  }
  function defaultRect() {
    const w = Math.min(560, Math.max(MIN_W, window.innerWidth - 24));
    const h = Math.max(MIN_H, window.innerHeight - 8); // 浮窗初始高度 = 页面高度（上下各留 4px）
    // 与终端浮窗贴左边缘一致，初始贴右边缘留 4px。
    return clampRect({ x: Math.max(4, window.innerWidth - w - 4), y: 4, w: w, h: h });
  }

  function syncTools() {
    head.title = uiMode === "float" ? "" : tx(HEAD_TIP);
    if (!tools) return;
    const labels = {
      min: tx("最小化"),
      restore: tx("还原"),
      max: maximized ? tx("缩回原始大小") : tx("放大到整个页面"),
      dock: tx("还原到页面")
    };
    tools.querySelectorAll("button[data-browser-act]").forEach(function (b) {
      const label = labels[b.getAttribute("data-browser-act")];
      if (!label) return;
      b.title = label;
      b.setAttribute("aria-label", label);
    });
    const maxBtn = tools.querySelector('button[data-browser-act="max"]');
    if (maxBtn) setModalMaxButton(maxBtn, maximized);
  }

  function floatAt(rect) {
    if (uiMode !== "float") {
      placeholder = document.createElement("div");
      placeholder.className = "browser-ph";
      placeholder.textContent = tx("目录面板已浮动");
      br.parentNode.insertBefore(placeholder, br);
      document.body.appendChild(br);
      br.classList.add("floating");
      uiMode = "float";
    }
    br.classList.remove("win-min");
    markTopSnap(br, false);
    minDockRemove(br);
    layoutMinDock();
    bringFloatToFront(br);
    applyRect(clampRect(rect));
    maximized = false;
    minimized = false;
    prevRect = null;
    minRect = null;
    syncTools();
  }

  function dock() {
    if (uiMode !== "float") return;
    br.classList.remove("floating", "win-min", "drag-over", "dragging");
    markTopSnap(br, false);
    br.style.left = br.style.top = br.style.width = br.style.height = br.style.zIndex = "";
    minDockRemove(br);
    layoutMinDock();
    if (placeholder && placeholder.parentNode) {
      placeholder.parentNode.insertBefore(br, placeholder);
      placeholder.remove();
    } else {
      document.querySelector("main").appendChild(br);
    }
    placeholder = null;
    uiMode = "dock";
    maximized = false;
    minimized = false;
    prevRect = null;
    minRect = null;
    syncTools();
  }

  function minimizeWin() {
    if (uiMode !== "float" || minimized) return;
    let r = currentRect();
    if (maximized && prevRect) {
      applyRect(clampRect(prevRect));
      r = currentRect();
    }
    minimized = true;
    maximized = false;
    prevRect = null;
    minRect = r;
    br.classList.add("win-min");
    bringFloatToFront(br);
    minDockAdd(br);
    layoutMinDock();
    syncTools();
  }

  function restoreWin() {
    if (uiMode !== "float") { floatAt(defaultRect()); return; }
    if (!minimized) { floatAt(defaultRect()); return; }
    minimized = false;
    maximized = false;
    prevRect = null;
    br.classList.remove("win-min");
    minDockRemove(br);
    layoutMinDock();
    bringFloatToFront(br);
    if (minRect) applyRect(clampRect(minRect));
    minRect = null;
    syncTools();
  }

  function toggleMax() {
    if (uiMode !== "float") return;
    if (minimized) restoreWin();
    if (maximized) {
      maximized = false;
      if (prevRect) applyRect(clampRect(prevRect));
      prevRect = null;
    } else {
      prevRect = currentRect();
      maximized = true;
      applyRect(clampRect(maxRect()));
    }
    syncTools();
  }

  if (tools) {
    tools.addEventListener("click", function (e) {
      const btn = e.target.closest("button[data-browser-act]");
      if (!btn) return;
      e.stopPropagation();
      const act = btn.getAttribute("data-browser-act");
      if (act === "dock") { dock(); return; }
      if (uiMode !== "float") floatAt(defaultRect());
      if (act === "min") { minimizeWin(); return; }
      if (act === "restore") { restoreWin(); return; }
      if (act === "max") { toggleMax(); return; }
    });
  }

  // 点击顶栏只负责“停靠态 → 浮窗”；浮窗态点击顶栏不再还原到页面，
  // 还原统一交给顶栏最右侧的“还原到页面”按钮。
  head.addEventListener("click", function (e) {
    if (e.target.closest("button,input,a")) return;
    if (uiMode === "float") {
      if (minimized) { e.stopPropagation(); restoreWin(); }
      return;
    }
    floatAt(defaultRect());
    toast(tx("目录面板已浮动"));
  });

  // 双击顶栏：最大化 / 再次双击还原（跳过按钮与链接；最小化态交给单击还原）
  head.addEventListener("dblclick", function (e) {
    if (e.target.closest("button,input,a")) return;
    if (minimized) restoreWin();
    if (uiMode !== "float") floatAt(defaultRect());
    e.preventDefault();
    e.stopPropagation();
    toggleMax();
  });

  head.addEventListener("pointerdown", function (e) {
    if (e.button !== 0) return;
    if (uiMode !== "float" || minimized || e.target.closest("button,input,a")) return;
    const r = currentRect();
    drag = { dx: e.clientX - r.x, dy: e.clientY - r.y, w: r.w, h: r.h, id: e.pointerId };
    try { head.setPointerCapture(e.pointerId); } catch (err) { /* 忽略 */ }
    e.preventDefault();
  });
  head.addEventListener("pointermove", function (e) {
    if (!drag) return;
    e.preventDefault();
    const raw = { x: e.clientX - drag.dx, y: e.clientY - drag.dy, w: drag.w, h: drag.h };
    const r = clampRect(raw);
    if (raw.y <= (drag.snap ? TOP_SNAP_HYST : TOP_SNAP_Y)) {
      if (!drag.snap) drag.prev = { w: r.w, h: r.h };
      drag.snap = true;
      const snapped = topSnapRect(r);
      drag.w = snapped.w;
      drag.h = snapped.h;
      applyRect(snapped);
      markTopSnap(br, true);
    } else {
      if (drag.snap && drag.prev) { drag.w = drag.prev.w; drag.h = drag.prev.h; }
      drag.snap = false;
      markTopSnap(br, false);
      applyRect(clampRect({ x: e.clientX - drag.dx, y: raw.y, w: drag.w, h: drag.h }));
    }
    if (maximized) { maximized = false; syncTools(); }
  });
  const endDrag = function () {
    if (!drag) return;
    try { head.releasePointerCapture(drag.id); } catch (err) { /* 忽略 */ }
    drag = null;
  };
  head.addEventListener("pointerup", endDrag);
  head.addEventListener("pointercancel", endDrag);

  // 四边/四角缩放：与终端浮窗一致，通过独立的热区拖动改变几何。
  br.querySelectorAll(".browser-rh").forEach(function (handle) {
    handle.addEventListener("pointerdown", function (e) {
      if (uiMode !== "float" || minimized || maximized) return;
      markTopSnap(br, false);
      const cls = handle.className.split(/\s+/).filter(Boolean);
      const part = (cls.find(function (c) { return c.indexOf("brh-") === 0; }) || "").slice(4);
      if (!part) return;
      const r = currentRect();
      resize = { part: part, x: e.clientX, y: e.clientY,
                 left: r.x, top: r.y, w: r.w, h: r.h, id: e.pointerId };
      try { handle.setPointerCapture(e.pointerId); } catch (err) { /* 忽略 */ }
      e.preventDefault();
      e.stopPropagation();
    });
    handle.addEventListener("pointermove", function (e) {
      if (!resize) return;
      const dx = e.clientX - resize.x, dy = e.clientY - resize.y;
      let x = resize.left, y = resize.top, w = resize.w, h = resize.h;
      const p = resize.part;
      if (p.indexOf("r") >= 0) w = resize.w + dx;
      if (p.indexOf("l") >= 0) { w = Math.max(MIN_W, resize.w - dx); x = resize.left + (resize.w - w); }
      if (p.indexOf("b") >= 0) h = resize.h + dy;
      if (p.indexOf("t") >= 0) { h = Math.max(MIN_H, resize.h - dy); y = resize.top + (resize.h - h); }
      applyRect(clampRect({ x: x, y: y, w: w, h: h }));
    });
    const endResize = function () {
      if (!resize) return;
      try { handle.releasePointerCapture(resize.id); } catch (err) { /* 忽略 */ }
      resize = null;
    };
    handle.addEventListener("pointerup", endResize);
    handle.addEventListener("pointercancel", endResize);
  });

  window.addEventListener("resize", function () {
    if (uiMode !== "float") return;
    if (maximized) applyRect(clampRect(maxRect()));
    else applyRect(clampRect(currentRect()));
  });
}

function walkDroppedEntry(entry, prefix, out) {
  return new Promise(function (resolve) {
    if (entry.isFile) {
      entry.file(function (file) { out.push({ file: file, path: prefix + file.name }); resolve(); },
                 function () { resolve(); });
    } else if (entry.isDirectory) {
      out.push({ dir: prefix + entry.name });
      const reader = entry.createReader();
      const read = function () {
        reader.readEntries(function (entries) {
          let chain = Promise.resolve();
          entries.forEach(function (child) {
            chain = chain.then(function () {
              return walkDroppedEntry(child, prefix + entry.name + "/", out);
            });
          });
          chain.then(function () { if (entries.length) read(); else resolve(); });
        }, function () { resolve(); });
      };
      read();
    } else resolve();
  });
}

async function collectDropped(dt) {
  const out = [];
  const items = Array.prototype.slice.call(dt.items || []);
  for (const item of items) {
    if (item.kind !== "file") continue;
    const entry = item.webkitGetAsEntry && item.webkitGetAsEntry();
    if (entry) await walkDroppedEntry(entry, "", out);
  }
  if (!out.length) {
    Array.prototype.forEach.call(dt.files || [], function (file) {
      out.push({ file: file, path: file.webkitRelativePath || file.name });
    });
  }
  return out;
}

async function uploadDropped(dt) {
  const items = await collectDropped(dt);
  if (!items.length) return;
  toast(tx("正在上传 ") + items.length + tx(" 项…"));
  let good = 0;
  let failed = 0;
  for (const item of items) {
    try {
      const headers = { "X-Upload-Dir": state.cwd, "X-File-Path": encodeURIComponent(item.path) };
      let body = "";
      if (item.dir) headers["X-File-Kind"] = "dir";
      else { headers["X-File-Kind"] = "file"; body = item.file; }
      const res = await fetch(withSid("/api/upload"), { method: "POST", headers: headers, body: body });
      if (!res.ok) {
        let data = {};
        try { data = await res.json(); } catch (e) { /* 忽略 */ }
        throw new Error(data.error || res.statusText);
      }
      good += 1;
    } catch (err) { failed += 1; console.error(err); }
  }
  toast(tx("已上传 ") + good + tx(" 项") + (failed ? " · " + tx("上传失败：") + failed : ""), failed > 0);
  load(state.cwd, true);
}

function initBrowserDrop() {
  const br = $("browser");
  if (!br) return;
  br.dataset.dropHint = tx("拖入文件或目录以上传");
  const dropRow = $("dropRow");
  if (dropRow) dropRow.dataset.hint = tx("拖入文件或目录以上传");
  const hasFiles = function (e) {
    return Array.prototype.indexOf.call((e.dataTransfer && e.dataTransfer.types) || [], "Files") >= 0;
  };
  br.addEventListener("dragenter", function (e) {
    if (!hasFiles(e)) return;
    e.preventDefault();
    br.classList.add("drag-over");
  });
  br.addEventListener("dragover", function (e) {
    if (!hasFiles(e)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "copy";
  });
  br.addEventListener("dragleave", function (e) {
    if (!br.contains(e.relatedTarget)) br.classList.remove("drag-over");
  });
  br.addEventListener("drop", function (e) {
    if (!hasFiles(e)) return;
    e.preventDefault();
    br.classList.remove("drag-over");
    uploadDropped(e.dataTransfer);
  });
}

function showBrowser() {
  // 文件浮窗不再随目录切换关闭；只有没有浮窗时才重置结构状态。
  if (!anyViewerOpen()) {
    MC = freshMolCtx();
    molSyncPanButton();
    molSyncMeasureButton();
    molSyncSelectButton();
    activeMask = null;
  }
  state.viewing = null;
  state.selected.clear();
  syncDownloadButton();
  $("browser").classList.remove("hidden");
}

// 页面导航到新目录后，把终端 cwd 同步到同一路径。
// 用 state.lastCwd（syncCwd 已记录终端真实 cwd）比较，避免来回 cd 形成循环。
function syncTermToDir(pathLabel) {
  if (!state.term || !pathLabel) return;
  const abs = absNormPath(pathLabel, "/");
  const cur = state.lastCwd ? absNormPath(state.lastCwd, "/") : "";
  if (cur && cur === abs) return;
  // 软链接目录：终端真实 cwd 是链接目标，与页面逻辑路径不同；
  // 记住最近一次发出的逻辑路径，避免每次刷新都重复 cd。
  if (state.lastTermTarget === abs) return;
  state.lastTermTarget = abs;
  sendTermCd(abs).catch(function () { /* 终端不可用则忽略 */ });
}

function signatureOf(data) {
  return data.path + "|" + data.entries.map(function (entry) {
    return [entry.name, entry.dir ? 1 : 0, entry.kind, entry.size,
            entry.kind === "image" ? entry.ts : 0].join(":");
  }).join("|");
}

async function watchDir() {
  if (document.hidden) return;
  try {
    // 打开结构/文件浮窗时也会持续监测目录增删；刷新期间 load() 里的
    // showBrowser() 会清掉 state.viewing，这里在刷新后恢复，避免正在查看的文件状态丢失。
    const viewingBefore = state.viewing;
    const data = await api("/api/list?path=" + q(state.cwd));
    if (signatureOf(data) === state.signature) return;
    await load(state.cwd, true);
    state.viewing = viewingBefore;
  } catch (err) { /* 忽略目录监测错误 */ }
}

// 图片缩略图布局：按当前目录图片数量与可用宽度/视口高度动态计算列数和高度。
// 单图按两列布局的“单张瓦片”尺寸计算，与两图时的缩略图大小一致并居中；
// 多图按最小瓦片宽度排布，行数越多单张越矮，避免整页被图片撑满。
function molLayoutGallery() {
  const gallery = $("gallery");
  if (!gallery || gallery.classList.contains("hidden")) return;
  const count = gallery.querySelectorAll(".shot").length;
  if (!count) return;
  const W = gallery.clientWidth || (gallery.parentElement && gallery.parentElement.clientWidth) || window.innerWidth || 900;
  const vh = window.innerHeight || 800;
  const gap = 16;
  // 单图借用两图的布局参数计算尺寸，保证瓦片大小完全相同。
  const layoutCount = Math.max(count, 2);
  const minTile = W < 640 ? 150 : 210;
  let cols = Math.max(2, Math.min(6, Math.floor((W + gap) / (minTile + gap))));
  cols = Math.min(cols, layoutCount);
  const rows = Math.ceil(layoutCount / cols);
  const tileW = Math.max(80, (W - (cols - 1) * gap) / cols);
  const budget = Math.min(Math.max(260, vh * 0.72), 760);
  const maxH = Math.min(380, Math.max(180, vh * 0.42));
  let h = Math.floor((budget - (rows - 1) * gap - rows * 36) / rows);
  h = Math.max(130, Math.min(maxH, h));
  h = Math.min(h, Math.max(130, Math.round(tileW * 0.85)));
  if (count === 1) {
    gallery.style.gridTemplateColumns = tileW + "px";
    gallery.style.justifyContent = "center";
  } else {
    gallery.style.gridTemplateColumns = "repeat(" + cols + ", minmax(0, 1fr))";
    gallery.style.justifyContent = "";
  }
  Array.prototype.forEach.call(gallery.querySelectorAll(".shot img"), function (img) {
    img.style.height = h + "px";
  });
}
let galleryResizeTimer = null;
window.addEventListener("resize", function () {
  clearTimeout(galleryResizeTimer);
  galleryResizeTimer = setTimeout(molLayoutGallery, 120);
});

async function load(path, quiet) {
  // 真正切换目录前，只处理未保存的文本修改。3D 视图是独立浮窗，切换目录时
  // 不询问是否存档；关闭视图窗口时仍会照常确认。
  if (path !== state.cwd) {
    const pending = dirtyMasks().filter(function (m) {
      return m.dataset.baseId !== "molView";
    });
    if (pending.length && !(await resolveUnsaved(pending))) return false;
  }
  try {
    const data = await api("/api/list?path=" + q(path));
    if (data.path !== state.cwd) closeMenu();
    state.cwd = data.path;
    state.signature = signatureOf(data);
    state.viewing = null;
    let basePath = data.root;
    while (basePath.length > 1 && basePath.endsWith("/")) { basePath = basePath.slice(0, -1); }
    if (basePath === "/") { basePath = ""; }
    let pathLabel;
    if (data.path.charAt(0) === "/") pathLabel = data.path;
    else pathLabel = data.path ? basePath + "/" + data.path : (basePath || "/");
    const pathInput = $("pathNote");
    pathInput.value = pathLabel;
    pathInput.dataset.label = pathLabel;
    renderCrumbs();
    showBrowser();

    const images = data.entries.filter(function (entry) {
      return !entry.dir && entry.kind === "image";
    });
    const others = data.entries.filter(function (entry) {
      return entry.dir || entry.kind !== "image";
    });

    const gallery = $("gallery");
    gallery.innerHTML = "";
    gallery.classList.toggle("hidden", images.length === 0);
    gallery.classList.toggle("g1", images.length === 1);
    gallery.classList.toggle("g2", images.length === 2);
    gallery.classList.toggle("g3", images.length >= 3);
    images.forEach(function (entry) {
      const tile = document.createElement("div");
      tile.className = "shot";
      const img = document.createElement("img");
      img.loading = "lazy";
      img.alt = entry.name;
      img.src = withSid("/raw?path=" + q(entry.path)) + "&v=" + encodeURIComponent(entry.ts);
      const cap = document.createElement("span");
      cap.className = "shot-name";
      cap.textContent = entry.name;
      const meta = document.createElement("span");
      meta.className = "chip-meta shot-meta";
      const metaTag = document.createElement("span");
      metaTag.className = "meta-tag";
      metaTag.textContent = tx("图片");
      meta.appendChild(metaTag);
      meta.appendChild(document.createTextNode(" · " + fmtSize(entry.size) + " · " + entry.mtime));
      tile.appendChild(img);
      tile.appendChild(cap);
      tile.appendChild(meta);
      addSelectBox(tile, entry);
      bindEntry(tile, entry);
      gallery.appendChild(tile);
    });
    molLayoutGallery();
    $("othersLabel").classList.toggle("hidden", images.length === 0 || others.length === 0);

    const rows = $("fileTable");
    rows.innerHTML = "";
    others.forEach(function (entry) {
      const card = document.createElement("div");
      card.className = "entry";

      const icon = document.createElement("span");
      icon.className = "ficon-wrap";
      icon.innerHTML = fileIconSvg(entry);
      card.appendChild(icon);

      const wrap = document.createElement("div");
      wrap.className = "name";
      const label = document.createElement("span");
      label.className = "label";
      label.textContent = entry.name;
      wrap.appendChild(label);
      card.appendChild(wrap);

      // 类型标签不常驻，hover 时在大小前面显示。
      const ext = quickExt(entry.name);
      // 只要能以文本方式打开就显示“文本”：优先用服务端列表阶段的探测结果
      // （textLike 覆盖无扩展名/任意扩展名的文本，如 INCAR、.sh、.py），
      // 老服务或未探测到时回退扩展名白名单。只有既非文本、也非上面各类可预览文件时才显示“文件”。
      const isTextFile = entry.textLike === true || FICON_EXT[ext] === "text" || entry.kind === "largeText";
      const kindTag = entry.kind === "structure" ? "3D"
        : entry.kind === "pdf" ? tx("PDF")
        : entry.kind === "media" ? tx(entry.mediaType === "audio" ? "音频" : "视频")
        : entry.kind === "image" ? tx("图片")
        : QUICK_MD_EXTS.indexOf(ext) >= 0 ? tx("Markdown")
        : QUICK_TABLE_EXTS.indexOf(ext) >= 0 ? tx("表格")
        : ext === "json" ? "JSON"
        : ext === "xml" ? "XML"
        : ext === "xsd" ? "XSD"
        : isTextFile ? tx("文本") : tx("文件");
      const typeLabel = entry.dir ? tx("目录") : kindTag;

      const meta = document.createElement("span");
      meta.className = "chip-meta";
      const metaTag = document.createElement("span");
      metaTag.className = "meta-tag";
      metaTag.textContent = typeLabel;
      meta.appendChild(metaTag);
      meta.appendChild(document.createTextNode(" · " + fmtSize(entry.size) + " · " + entry.mtime));
      card.appendChild(meta);

      addSelectBox(card, entry);
      bindEntry(card, entry);
      rows.appendChild(card);
      // 名称被省略时才启用 hover 展开浮层。浮层相对 .name 左对齐向右展开，
      // 需在 hover 时按最近的可滚动容器右边缘限定宽度，超过则折行，避免被裁切。
      // 折行后浮层会向下伸展，实时把 hover 信息条推到浮层下方，避免遮挡类型/大小/时间。
      if (label.scrollWidth > label.clientWidth) {
        label.classList.add("clipped");
        label.addEventListener("mouseenter", function () {
          const host = label.closest(".browser-body") || document.documentElement;
          const left = label.getBoundingClientRect().left;
          const right = host.getBoundingClientRect().right;
          const avail = Math.max(80, Math.floor(right - left - 12));
          label.style.setProperty("--tip-max", avail + "px");
          requestAnimationFrame(function () {
            const tipBottom = label.getBoundingClientRect().bottom;
            const cardBottom = card.getBoundingClientRect().bottom;
            const shift = Math.max(0, Math.ceil(tipBottom - cardBottom + 8));
            card.style.setProperty("--meta-shift", shift + "px");
          });
        });
        label.addEventListener("mouseleave", function () {
          card.style.removeProperty("--meta-shift");
        });
      }
    });
    $("fileTable").classList.toggle("hidden", others.length === 0);
    $("empty").classList.toggle("hidden", data.entries.length > 0);
    // 点击目录/面包屑/右键进入目录后，让终端 cwd 跟随页面目录。
    syncTermToDir(pathLabel);
  } catch (err) {
    if (!quiet) toast(err.message, true);
  }
}

function setQuickAction(label, icon) {
  const action = $("quickAction");
  const text = tx(label);
  action.classList.toggle("win-icon", icon);
  action.querySelector(".win-glyph").classList.toggle("hidden", !icon);
  action.querySelector(".action-text").textContent = icon ? "" : text;
  action.title = text;
  action.setAttribute("aria-label", text);
}

// 新建目录/新建文本/重命名弹窗：顶栏只保留“存档”“关闭”两个按钮。
function setQuickDialogToolbar(onSave) {
  const view = $("quickView");
  const min = view.querySelector(".min-btn");
  const restore = view.querySelector(".restore-btn");
  if (min) min.classList.add("hidden");
  if (restore) restore.classList.add("hidden");
  $("btnQuickMax").classList.add("hidden");
  const action = $("quickAction");
  action.classList.add("hidden");
  action.onclick = null;
  const archive = $("quickArchive");
  archive.classList.remove("hidden");
  archive.disabled = false;
  archive.onclick = onSave;
}

// 普通文件预览弹窗：恢复最小化/还原按钮。
function resetQuickToolbar() {
  const view = $("quickView");
  const min = view.querySelector(".min-btn");
  const restore = view.querySelector(".restore-btn");
  if (min) min.classList.remove("hidden");
  if (restore) restore.classList.remove("hidden");
}

function closeQuick() {
  clearDirty($("quickView"));
  var qh = $("quickView") && $("quickView").querySelector(".mol-head");
  if (qh && typeof floatTargetFrom === "function") closeDetachedFloat(floatTargetFrom(qh), true);
  resetModalMax($("quickView"));
  $("quickView").classList.add("hidden");
  $("quickView").classList.remove("image-mode");
  $("quickView").classList.remove("preview");
  $("btnQuickMax").classList.remove("hidden");
  resetQuickToolbar();
  $("quickBody").innerHTML = "";
  const oldStatus = $("quickName").querySelector(".large-text-status");
  if (oldStatus) oldStatus.remove();
  resetQuickMedia();
  $("quickAction").onclick = null;
  $("quickAction").classList.add("hidden");
  $("quickArchive").onclick = null;
  $("quickArchive").classList.add("hidden");
  $("quickArchive").disabled = false;
  activeMask = null;
  if (!anyViewerOpen() && state.viewing) state.viewing = null;
}

/* 大文本只加载视窗附近的行，滚动右侧滚动条时按行号重新取窗口。 */
function openLargeTextView(path, data, rawUrl, body, action, archive) {
  const LINE_H = 20;
  const WINDOW = 800;
  const EDGE = 120;
  const total = Math.max(1, Number(data.totalLines || 1));
  setQuickAction("下载到电脑", true);
  action.onclick = function () { window.open(rawUrl, "_blank"); };
  archive.classList.add("hidden");
  archive.disabled = true;
  archive.onclick = null;

  const wrap = document.createElement("div");
  wrap.className = "large-text-view";
  wrap.innerHTML =
    '<div class="large-text-scroll" tabindex="0">' +
      '<div class="large-text-spacer" style="height:' + (total * LINE_H) + 'px"></div>' +
      '<pre class="large-text-window"></pre>' +
    "</div>";
  const scroll = wrap.querySelector(".large-text-scroll");
  const pre = wrap.querySelector(".large-text-window");
  const status = document.createElement("span");
  status.className = "large-text-status";
  $("quickName").appendChild(status);
  body.appendChild(wrap);

  let loadedStart = -1;
  let loadedCount = 0;
  let loading = false;
  let pending = null;
  let reqId = 0;
  let timer = null;

  function visibleLine() {
    return Math.max(0, Math.floor(scroll.scrollTop / LINE_H));
  }

  function render() {
    status.textContent = tx("只读分段加载") + " " + tx("已加载") + " " +
      (loadedStart + 1) + "-" + (loadedStart + loadedCount) + " / " + total + " " + tx("行");
  }

  function loadAround(line, force) {
    if (!force && loadedStart >= 0 && line >= loadedStart + EDGE &&
        line < loadedStart + loadedCount - EDGE) return;
    if (loading) { pending = line; return; }
    loading = true;
    const my = ++reqId;
    const start = Math.max(0, line - Math.floor(WINDOW / 2));
    api("/api/text?path=" + q(path) + "&start=" + start + "&count=" + WINDOW)
      .then(function (res) {
        if (my !== reqId || !wrap.isConnected) return;
        loadedStart = Number(res.start || 0);
        loadedCount = (res.lines || []).length;
        const chunk = (res.lines || []).join("\n");
        const xmlLabel = codeTextLabel(data.name);
        if (xmlLabel === "XML" || xmlLabel === "XSD") pre.innerHTML = xmlHighlight(chunk);
        else pre.textContent = chunk;
        pre.style.transform = "translateY(" + (loadedStart * LINE_H) + "px)";
        render();
      })
      .catch(function (err) {
        if (my !== reqId || !wrap.isConnected) return;
        status.textContent = tx("加载失败：") + err.message;
      })
      .finally(function () {
        loading = false;
        if (pending !== null) {
          const next = pending;
          pending = null;
          loadAround(next, true);
        }
      });
  }

  scroll.addEventListener("scroll", function () {
    const line = visibleLine();
    if (timer) clearTimeout(timer);
    timer = setTimeout(function () {
      loadAround(line + Math.max(1, Math.floor(scroll.clientHeight / LINE_H / 2)));
    }, 50);
  });
  setTimeout(function () { loadAround(0, true); }, 0);
}

function openQuick(path, data) {
  const mask = acquireMask("quickView", "view:" + path);
  clearDirty(mask);
  resetQuickToolbar();
  mask.dataset.dockTag = quickDockTag(data);
  state.viewing = path;
  $("quickView").classList.toggle("image-mode", data.kind === "image");
  $("quickView").classList.add("preview");
  $("quickName").textContent = data.name + " · " + fmtSize(data.size) + " · " + data.mtime;
  const body = $("quickBody");
  body.innerHTML = "";
  resetQuickMedia();
  const action = $("quickAction");
  action.classList.remove("hidden");
  action.disabled = false;
  const archive = $("quickArchive");
  archive.classList.add("hidden");
  archive.disabled = true;
  archive.onclick = null;
  const rawUrl = withSid(data.url || ("/raw?path=" + q(path)));
  if (data.kind === "pdf") {
    const frame = document.createElement("iframe");
    frame.className = "pdf-frame";
    frame.title = data.name;
    frame.src = rawUrl + "#view=FitH";
    body.appendChild(frame);
    setQuickAction("下载到电脑", true);
    action.onclick = function () { window.open(rawUrl, "_blank"); };
  } else if (data.kind === "media") {
    let media;
    if (data.mediaType === "audio") {
      const view = document.createElement("div");
      view.className = "audio-view";
      view.innerHTML = '<div class="audio-glyph"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 18V6l10-2v12M9 18a3 3 0 1 1-3-3c1.7 0 3 1.3 3 3zm10-2a3 3 0 1 1-3-3c1.7 0 3 1.3 3 3z"/></svg></div>' +
        "<div><div>" + escHtml(data.name) + '</div><div class="data-note">' + escHtml(tx("音频")) + "</div></div>";
      media = document.createElement("audio");
      media.preload = "metadata";
      media.src = rawUrl;
      view.appendChild(media);
      body.appendChild(view);
    } else {
      media = document.createElement("video");
      media.className = "quick-media";
      media.preload = "metadata";
      media.playsInline = true;
      media.src = rawUrl;
      body.appendChild(media);
    }
    quickMedia = media;
    $("quickPlayer").classList.remove("hidden");
    bindQuickMedia(media);
    setQuickAction("下载到电脑", true);
    action.onclick = function () { window.open(rawUrl, "_blank"); };
  } else if (data.kind === "image") {
    const box = document.createElement("div");
    box.className = "zoom-box";
    const img = document.createElement("img");
    img.src = rawUrl + "&v=" + Date.now();
    img.alt = data.name;
    img.draggable = false;
    box.appendChild(img);
    body.appendChild(box);
    bindImageZoom(box, img);
    setQuickAction("下载到电脑", true);
    action.onclick = function () { window.open(rawUrl, "_blank"); };
  } else if (data.kind === "largeText") {
    openLargeTextView(path, data, rawUrl, body, action, archive);
  } else if (data.kind === "hex") {
    const pre = document.createElement("pre");
    pre.className = "hex-view";
    const note = data.hexTruncated
      ? tx("仅显示前 {0} 字节（共 {1} 字节）").replace("{0}", String(data.hexLimit || 16384)).replace("{1}", String(data.size)) + "\n\n"
      : "";
    pre.textContent = note + (data.hex || "");
    body.appendChild(pre);
    setQuickAction("下载到电脑", true);
    action.onclick = function () { window.open(rawUrl, "_blank"); };
  } else {
    const ext = quickExt(data.name);
    if (QUICK_MD_EXTS.indexOf(ext) >= 0) {
      const view = document.createElement("div");
      view.className = "md-view";
      view.innerHTML = renderMarkdown(data.text || "");
      body.appendChild(view);
      setQuickAction("下载到电脑", true);
      action.onclick = function () { window.open(rawUrl, "_blank"); };
    } else if (QUICK_TABLE_EXTS.indexOf(ext) >= 0) {
      const view = document.createElement("div");
      view.innerHTML = renderDataTable(data.text || "", ext === "tsv" ? "\t" : ",");
      body.appendChild(view);
      setQuickAction("下载到电脑", true);
      action.onclick = function () { window.open(rawUrl, "_blank"); };
    } else if (ext === "json" || ext === "xml" || ext === "xsd") {
      body.innerHTML = ext === "json" ? renderJsonTree(data.text || "")
        : renderXmlText(data.text || "");
      setQuickAction("下载到电脑", true);
      action.onclick = function () { window.open(rawUrl, "_blank"); };
    } else {
      const area = document.createElement("textarea");
      area.value = data.text;
      area.spellcheck = false;
      area.addEventListener("input", function () {
        const changed = area.value !== data.text;
        archive.disabled = !changed;
        if (changed) markDirty(mask, { type: "text", path: path, name: data.name });
        else clearDirty(mask);
      });
      area.addEventListener("keydown", function (event) {
        if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
          event.preventDefault();
          saveQuick(path, data.name, area);
        }
      });
      body.appendChild(area);
      setQuickAction("下载到电脑", true);
      action.onclick = function () { window.open(rawUrl, "_blank"); };
      // 文本文件在下载按钮左边显示“存档”：保存修改到服务器；未修改时不可点击
      archive.classList.remove("hidden");
      archive.disabled = true;
      archive.onclick = function () { saveQuick(path, data.name, area); };
    }
  }
  $("quickView").classList.remove("hidden");
  const area = body.querySelector("textarea");
  if (area) {
    area.focus();
    area.setSelectionRange(0, 0);
    area.scrollTop = 0;
  }
}

function bindImageZoom(box, img) {
  let scale = 1;
  let ox = 0;
  let oy = 0;
  let rotation = 0;
  let drag = null;
  let idleTimer = null;
  let fitW = 0;
  let fitH = 0;
  const IDLE_MS = 2600;

  // 先让 CSS 的 max-width/max-height 决定 1:1 适配尺寸；放大时直接把 <img>
  // 的布局宽高按原始像素重新设置，由浏览器按原图重新采样，而不是把已光栅
  // 化的小尺寸合成层用 transform:scale 拉大（那样只会得到放大的缩略图）。
  function measureFit() {
    img.style.width = "";
    img.style.height = "";
    img.style.maxWidth = "";
    img.style.maxHeight = "";
    fitW = (img.offsetWidth || img.naturalWidth || box.clientWidth) || 1;
    fitH = (img.offsetHeight || img.naturalHeight || box.clientHeight) || 1;
  }

  // 左下角控件：复位按钮在缩放滑杆左边，↺/↻ 旋转按钮在缩放滑杆右边。
  // 闲置后淡到全透明，点一下图片再恢复半透明。
  const ctl = document.createElement("div");
  ctl.className = "zoom-ctl";
  ctl.setAttribute("role", "group");
  ctl.setAttribute("aria-label", tx("图片缩放"));
  const rot = document.createElement("div");
  rot.className = "mol-rot-group";
  rot.setAttribute("role", "group");
  rot.setAttribute("aria-label", tx("旋转"));
  rot.innerHTML =
    '<button id="imgRotL" class="tool-icon" type="button" title="' + tx("逆时针旋转") + '" aria-label="' + tx("逆时针旋转") + '"><span class="tool-glyph" aria-hidden="true">↺</span></button>' +
    '<button id="imgRotR" class="tool-icon" type="button" title="' + tx("顺时针旋转") + '" aria-label="' + tx("顺时针旋转") + '"><span class="tool-glyph" aria-hidden="true">↻</span></button>';
  const reset = document.createElement("button");
  reset.type = "button";
  reset.title = tx("恢复初始视图");
  reset.setAttribute("aria-label", reset.title);
  reset.innerHTML = '<span class="tool-glyph" aria-hidden="true">↫</span>';
  const slider = document.createElement("input");
  slider.type = "range";
  slider.min = "0.2";
  slider.max = "8";
  slider.step = "0.05";
  slider.value = "1";
  slider.title = tx("图片缩放");
  slider.setAttribute("aria-label", tx("图片缩放"));
  ctl.appendChild(reset);
  ctl.appendChild(slider);
  ctl.appendChild(rot);
  box.appendChild(ctl);

  function reveal() {
    ctl.classList.remove("idle");
    clearTimeout(idleTimer);
    idleTimer = setTimeout(function () { ctl.classList.add("idle"); }, IDLE_MS);
  }
  function apply() {
    if (!fitW || !fitH) measureFit();
    img.style.maxWidth = "none";
    img.style.maxHeight = "none";
    img.style.width = (fitW * scale) + "px";
    img.style.height = (fitH * scale) + "px";
    img.style.transform = "translate(" + ox + "px," + oy + "px) rotate(" + rotation + "deg)";
    slider.value = String(scale);
  }
  function resetView() {
    scale = 1;
    ox = 0;
    oy = 0;
    rotation = 0;
    measureFit();
    apply();
    reveal();
  }
  function rotateBy(delta) {
    rotation = ((rotation + delta) % 360 + 360) % 360;
    apply();
    reveal();
  }
  rot.querySelector("#imgRotL").onclick = function (event) {
    event.stopPropagation();
    rotateBy(-90);
  };
  rot.querySelector("#imgRotR").onclick = function (event) {
    event.stopPropagation();
    rotateBy(90);
  };
  reset.addEventListener("click", function (event) {
    event.stopPropagation();
    resetView();
  });
  slider.addEventListener("input", function () {
    const next = Math.min(8, Math.max(0.2, Number(slider.value) || 1));
    const k = next / scale;
    ox = -k * ox;
    oy = -k * oy;
    scale = next;
    apply();
    reveal();
  });
  box.addEventListener("pointerdown", reveal, true);
  box.addEventListener("click", reveal, true);
  ctl.addEventListener("pointerenter", reveal);
  ctl.addEventListener("pointermove", reveal);

  box.addEventListener("wheel", function (event) {
    event.preventDefault();
    reveal();
    const rect = box.getBoundingClientRect();
    const cx = event.clientX - rect.left - rect.width / 2;
    const cy = event.clientY - rect.top - rect.height / 2;
    const next = Math.min(8, Math.max(0.2, scale * (event.deltaY < 0 ? 1.15 : 1 / 1.15)));
    if (next === scale) return;
    const k = next / scale;
    ox = cx - k * (cx - ox);
    oy = cy - k * (cy - oy);
    scale = next;
    apply();
  }, {passive: false});

  box.addEventListener("pointerdown", function (event) {
    if (event.target && event.target.closest && event.target.closest(".zoom-ctl")) return;
    if (event.button !== 0) return;
    drag = {x: event.clientX - ox, y: event.clientY - oy};
    box.classList.add("dragging");
    box.setPointerCapture(event.pointerId);
  });
  box.addEventListener("pointermove", function (event) {
    if (!drag) return;
    ox = event.clientX - drag.x;
    oy = event.clientY - drag.y;
    apply();
  });
  function endDrag() {
    drag = null;
    box.classList.remove("dragging");
  }
  box.addEventListener("pointerup", endDrag);
  box.addEventListener("pointercancel", endDrag);

  box.addEventListener("dblclick", function (event) {
    if (event.target && event.target.closest && event.target.closest(".zoom-ctl")) return;
    resetView();
  });
  if (img.complete && img.naturalWidth) measureFit();
  img.addEventListener("load", function () { measureFit(); apply(); });
  let fitTimer = null;
  window.addEventListener("resize", function () {
    if (fitTimer) clearTimeout(fitTimer);
    fitTimer = setTimeout(function () { measureFit(); apply(); }, 120);
  });
  reveal();
}

// 只读文本另存为弹窗：原路径补写权限失败后才打开；返回 {ok, path, data}。
async function openTextSaveAsDialog(path, name, text) {
  const box = $("textSaveAsBox");
  const title = $("textSaveAsTitle");
  const note = $("textSaveAsNote");
  const input = $("textSaveAsName");
  const okBtn = $("textSaveAsOk");
  const cancelBtn = $("textSaveAsCancel");
  const slash = Math.max(String(path || "").lastIndexOf("/"), String(path || "").lastIndexOf("\\"));
  const dir = slash >= 0 ? String(path).substring(0, slash + 1) : "";
  title.textContent = tx("只读文件无法添加写权限，是否另存为？");
  note.textContent = name || String(path || "");
  input.value = name || "copy.txt";
  okBtn.disabled = false;

  return await new Promise(function (resolve) {
    const close = function () { box.classList.add("hidden"); };
    const onSave = async function () {
      const val = input.value.trim();
      if (!val) { toast(tx("请输入文件名"), true); return; }
      okBtn.disabled = true;
      try {
        const outPath = dir + val;
        const data = await api("/api/file", {
          method: "POST",
          headers: {"Content-Type": "application/json"},
          body: JSON.stringify({path: outPath, text: text})
        });
        close();
        toast(tx("已另存为") + " " + val);
        resolve({ok: true, path: outPath, data: data});
      } catch (err) {
        toast(tx("另存为失败：") + err.message, true);
        okBtn.disabled = false;
      }
    };
    const onCancel = function () { close(); resolve({ok: false}); };
    okBtn.onclick = onSave;
    cancelBtn.onclick = onCancel;
    input.onkeydown = function (ev) {
      if (ev.key === "Enter") { ev.preventDefault(); onSave(); }
      else if (ev.key === "Escape") { ev.preventDefault(); onCancel(); }
    };
    box.classList.remove("hidden");
    input.focus();
    const dot = input.value.lastIndexOf(".");
    input.setSelectionRange(0, dot > 0 ? dot : input.value.length);
  });
}

async function saveQuick(path, name, area) {
  const action = $("quickArchive");
  if (action) action.disabled = true;
  const text = area.value;
  let saved = false;
  try {
    const data = await api("/api/file", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({path: path, text: text})
    });
    $("quickName").textContent = name + " · " + fmtSize(data.size) + " · " + data.mtime;
    const mask = area.closest && area.closest(".mol-mask");
    if (mask) clearDirty(mask);
    if (action) action.disabled = true;
    toast("已存档 " + data.path);
    saved = true;
  } catch (err) {
    if (err.code === "READONLY_SAVE_AS") {
      const result = await openTextSaveAsDialog(path, name, text);
      if (result && result.ok) {
        $("quickName").textContent = name + " · " + fmtSize(result.data.size) + " · " + result.data.mtime;
        const mask = area.closest && area.closest(".mol-mask");
        if (mask) clearDirty(mask);
        if (action) action.disabled = true;
        saved = true;
      } else {
        toast(tx("已取消另存为"), true);
        if (action) action.disabled = false;
      }
    } else {
      toast(err.message, true);
      if (action) action.disabled = false;
    }
  }
  return saved;
}

function openRename(entry) {
  acquireMask("quickView", "rename:" + entry.path);
  resetQuickMedia();
  $("quickView").classList.remove("image-mode");
  $("quickView").classList.remove("preview");
  state.viewing = entry.path;
  $("quickName").textContent = tx("重命名 · ") + entry.name;
  const body = $("quickBody");
  body.innerHTML = "";
  const input = document.createElement("input");
  input.className = "rename-input";
  input.value = entry.name;
  input.spellcheck = false;
  body.appendChild(input);
  setQuickDialogToolbar(function () { doRename(entry, input); });
  input.addEventListener("keydown", function (event) {
    if (event.key === "Enter") {
      event.preventDefault();
      doRename(entry, input);
    }
  });
  $("quickView").classList.remove("hidden");
  input.focus();
  const dot = entry.name.lastIndexOf(".");
  if (dot > 0) input.setSelectionRange(0, dot);
  else input.select();
}

async function doRename(entry, input) {
  const name = input.value.trim();
  if (!name) { toast("名称不能为空", true); return; }
  if (name === entry.name) { closeQuick(); return; }
  const action = $("quickArchive");
  action.disabled = true;
  try {
    const data = await api("/api/rename", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({path: entry.path, name: name})
    });
    closeQuick();
    toast("已重命名为 " + data.name);
    await load(state.cwd, true);
  } catch (err) {
    toast(err.message, true);
    action.disabled = false;
  }
}

function openNewText() {
  acquireMask("quickView");
  resetQuickMedia();
  $("quickView").classList.remove("image-mode");
  $("quickView").classList.remove("preview");
  state.viewing = state.cwd || "/";
  $("quickName").textContent = tx("新建文本文件 · ") + (state.cwd || tx("运行目录"));
  const body = $("quickBody");
  body.innerHTML = "";
  const input = document.createElement("input");
  input.className = "rename-input";
  input.value = tx("新建文本.txt");
  input.spellcheck = false;
  input.placeholder = tx("输入文件名");
  body.appendChild(input);
  setQuickDialogToolbar(function () { createText(input); });
  input.addEventListener("keydown", function (event) {
    if (event.key === "Enter") {
      event.preventDefault();
      createText(input);
    }
  });
  $("quickView").classList.remove("hidden");
  input.focus();
  input.setSelectionRange(0, input.value.lastIndexOf("."));
}

function openNewDir() {
  acquireMask("quickView");
  resetQuickMedia();
  $("quickView").classList.remove("image-mode");
  $("quickView").classList.remove("preview");
  state.viewing = state.cwd || "/";
  $("quickName").textContent = tx("新建目录 · ") + (state.cwd || tx("运行目录"));
  const body = $("quickBody");
  body.innerHTML = "";
  const input = document.createElement("input");
  input.className = "rename-input";
  input.value = tx("新建文件夹");
  input.spellcheck = false;
  input.placeholder = tx("输入目录名");
  body.appendChild(input);
  setQuickDialogToolbar(function () { createDir(input); });
  input.addEventListener("keydown", function (event) {
    if (event.key === "Enter") { event.preventDefault(); createDir(input); }
  });
  $("quickView").classList.remove("hidden");
  input.focus();
  input.select();
}

async function createText(input) {
  const name = input.value.trim();
  if (!name) { toast("请输入文件名", true); return; }
  const action = $("quickArchive");
  action.disabled = true;
  try {
    const data = await api("/api/new", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({path: state.cwd, name: name})
    });
    closeQuick();
    toast("已创建 " + data.name);
    await load(state.cwd, true);
    openFile(data.path, false);
  } catch (err) {
    toast(err.message, true);
    action.disabled = false;
  }
}

async function createDir(input) {
  const name = input.value.trim();
  if (!name) { toast("请输入目录名", true); return; }
  const action = $("quickArchive");
  action.disabled = true;
  try {
    const data = await api("/api/newdir", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({path: state.cwd, name: name})
    });
    closeQuick();
    toast("已创建目录 " + data.name);
    await load(state.cwd, true);
  } catch (err) {
    toast(err.message, true);
    action.disabled = false;
  }
}

function closeMenu() {
  const menu = $("fileMenu");
  if (menu.classList.contains("hidden")) return;
  menu.classList.add("hidden");
  menu.innerHTML = "";
}

function downloadFile(path) {
  window.open(withSid("/raw?path=" + q(path)), "_blank");
}

let confirmResolve = null;
function openConfirm(title, html, opts) {
  opts = opts || {};
  return new Promise(function (resolve) {
    confirmResolve = resolve;
    $("confirmTitle").textContent = tx(title || "确认");
    $("confirmMessage").innerHTML = html || "";
    const ok = $("confirmOk");
    ok.textContent = tx(opts.okText || "确定");
    ok.classList.toggle("danger", !!opts.danger);
    $("confirmCancel").textContent = tx(opts.cancelText || "取消");
    const extra = $("confirmExtra");
    if (extra) {
      extra.textContent = tx(opts.extraText || "不保存");
      extra.classList.toggle("hidden", !opts.extraText);
    }
    $("confirmMask").classList.remove("hidden");
  });
}
function closeConfirm(result) {
  const mask = $("confirmMask");
  if (mask.classList.contains("hidden")) return;
  mask.classList.add("hidden");
  if (confirmResolve) {
    confirmResolve(result);
    confirmResolve = null;
  }
}
$("confirmOk").onclick = function () { closeConfirm(true); };
$("confirmCancel").onclick = function () { closeConfirm(false); };
$("confirmExtra").onclick = function () { closeConfirm("extra"); };
$("confirmMask").addEventListener("click", function (ev) {
  if (ev.target === this) closeConfirm(false);
});
// 在全局 Escape 处理里也加确认弹窗
document.addEventListener("keydown", function (event) {
  if (event.key === "Escape" && confirmResolve) { closeConfirm(false); event.stopPropagation(); return; }
}, true);

/* ---- 未保存改动：文本编辑 / 3D 视图调整 ---- */
function maskDirty(mask) { return !!(mask && mask.dataset.dirty === "1"); }
function dirtyMasks() {
  return Array.prototype.slice.call(document.querySelectorAll(".mol-mask"))
    .filter(function (m) { return !m.classList.contains("hidden") && maskDirty(m); });
}
function markDirty(mask, info) {
  if (!mask) return;
  mask.dataset.dirty = "1";
  if (info) mask._unsaved = info;
}
function clearDirty(mask) {
  if (!mask) return;
  delete mask.dataset.dirty;
  delete mask._unsaved;
}
function maskOf(baseId) {
  if (activeMask && activeMask.dataset.baseId === baseId && !activeMask.classList.contains("hidden")) return activeMask;
  return document.querySelector('.mol-mask[data-base-id="' + baseId + '"]:not(.hidden)');
}
function setMolArchiveEnabled(on) {
  const btn = $("molArchive");
  if (btn) btn.disabled = !on;
  // 另存为按钮始终可点，不受是否打开结构影响 — 用户可以随时从当前视图存一份副本
}
// 是否有需要写回结构文件的改动。
// 注意：结构文件自带的固定原子（POSCAR 的 Selective dynamics、XSD/XTD 的约束）
// 在打开时就写进 MC.atomFixed，它们本来就在文件中，不能算作未存档改动，
// 否则只旋转一下这类结构的视角也会在关闭时被询问存档。
// 用户本次会话里真正改过固定状态会置 MC.fixDirty，用它来判断即可。
function molHasStructChanges() {
  if (!MC) return false;
  return !!(Object.keys(MC.atomEdits || {}).length ||
            Object.keys(MC.atomDeleted || {}).length ||
            (MC.atomAdditions || []).length ||
            Object.keys(MC.atomElementChanges || {}).length ||
            MC.fixDirty);
}
function molMarkViewDirty() {
  if (!MC || !MC.viewDirtyArmed) return;
  // 视角/投影/帧/样式/原子颜色/选中/测量等显示类改动实时写入 <结构>_mcta.json，
  // 不再需要点“存档”，也不把浮窗标为未保存。
  if (typeof molAutoSaveArchive === "function") molAutoSaveArchive();
  // 只有增减原子/键、移动/删除、固定原子等需要写回结构文件的改动仍启用“存档”。
  if (!molHasStructChanges()) return;
  const mask = maskOf("molView");
  if (mask) markDirty(mask, { type: "view" });
  setMolArchiveEnabled(true);
}

let molSaveResolve = null;
function saveMolView() {
  const mask = maskOf("molView");
  if (!mask || !MC.viewer) return Promise.resolve(false);
  openMolSave();
  return new Promise(function (resolve) { molSaveResolve = resolve; });
}

// 逐个处理未保存窗口：返回 true 可继续关闭/切换，false 表示用户取消。
async function resolveUnsaved(list) {
  const masks = list || dirtyMasks();
  for (let i = 0; i < masks.length; i++) {
    const mask = masks[i];
    if (!maskDirty(mask)) continue;
    switchMask(mask);
    const info = mask._unsaved || {};
    if (mask.dataset.baseId === "molView") {
      const answer = await openConfirm("结构已修改", tx("是否存档当前结构？"),
        { okText: "存档", extraText: "不保存", cancelText: "取消" });
      if (answer === false) return false;
      if (answer === true && !(await molSaveArchive())) return false;
    } else {
      const answer = await openConfirm("文件已修改",
        tx("文件已修改") + "：" + escHtml(info.name || "") + "，" + tx("是否存档修改？"),
        { okText: "存档", extraText: "不保存", cancelText: "取消" });
      if (answer === false) return false;
      if (answer === true) {
        const area = mask.querySelector("textarea");
        if (area && !(await saveQuick(info.path || "", info.name || "", area))) return false;
      }
    }
    clearDirty(mask);
  }
  return true;
}

async function closeQuickWithConfirm() {
  const mask = maskOf("quickView");
  if (!mask) { closeQuick(); return; }
  if (!(await resolveUnsaved([mask]))) return;
  switchMask(mask);
  closeQuick();
}

async function closeStructureWithConfirm() {
  const mask = maskOf("molView");
  if (!mask) { closeStructure(); return; }
  // 显示类改动为自动保存：关闭前把合并窗口里尚未落盘的改动立即写入。
  if (typeof molAutoSaveArchive === "function") molAutoSaveArchive(true);
  // 先问存档（用户取消则返回，什么都不做）
  if (!(await resolveUnsaved([mask]))) return;
  // 存档/不保存后，再问另存为（cif/xyz + 有固定原子时）
  if (typeof molPromptSaveAsForFixed === "function") {
    await molPromptSaveAsForFixed();
  }
  switchMask(mask);
  closeStructure();
}

window.addEventListener("beforeunload", function (ev) {
  if (!dirtyMasks().length) return;
  ev.preventDefault();
  ev.returnValue = "";
});

async function confirmDelete(entry) {
  const label = entry.dir ? "删除目录" : "删除文件";
  const ok = await openConfirm(tx(label),
    tx("确定删除 <b>") + escHtml(entry.name) + tx("</b> 吗？<br>此操作不可恢复。"),
    { danger: true, okText: "删除" });
  if (!ok) return;
  try {
    await api("/api/delete", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({path: entry.path})
    });
    toast("已删除 " + entry.name);
    await load(state.cwd, true);
  } catch (err) {
    toast(err.message, true);
  }
}

function openMenu(entry, x, y) {
  const menu = $("fileMenu");
  menu.innerHTML = "";
  function add(label, fn) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = tx(label);
    btn.onclick = function () { closeMenu(); fn(); };
    menu.appendChild(btn);
  }
  if (entry.dir) {
    add("进入目录", function () { load(entry.path); });
  } else if (entry.kind === "structure") {
    add("查看立体构型", function () { openStructure(entry.path); });
    add("打开文本", function () { openFile(entry.path, false); });
  } else if (entry.kind === "image") {
    add("查看图片", function () { openFile(entry.path, false); });
  } else {
    add("打开", function () { openFile(entry.path, false); });
  }
  add("重命名", function () { openRename(entry); });
  if (!entry.dir) add("下载", function () { downloadFile(entry.path); });
  add("删除", function () { confirmDelete(entry); });
  // 目录面板浮动后会被 bringFloatToFront 提到 floatZ(30+)，菜单须高于当前浮窗
  // 才能看见；但保持低于最小化停靠图标(MIN_DOCK_Z)与确认对话框。
  menu.style.zIndex = String(Math.min(Math.max(14, floatZ + 1), MIN_DOCK_Z - 1));
  menu.classList.remove("hidden");
  const rect = menu.getBoundingClientRect();
  menu.style.left = Math.max(8, Math.min(x, window.innerWidth - rect.width - 8)) + "px";
  menu.style.top = Math.max(8, Math.min(y, window.innerHeight - rect.height - 8)) + "px";
}

function winPopoverSupported(el) {
  return !!(el && typeof el.showPopover === "function" && typeof el.hidePopover === "function");
}

function detachedKind() {
  return new URLSearchParams(location.search).get("detach") || "";
}

function isDetachedFrame() {
  return window.top !== window || !!detachedKind();
}

function isDetachedBrowser() {
  return detachedKind() === "browser";
}

function detachKey(kind, path) {
  return (kind || "") + "::" + (path || "");
}

var _mctaDetached = {};

function clickFloatAct(root, prefix, act) {
  const b = root && root.querySelector
    ? root.querySelector('button[data-' + prefix + '-act="' + act + '"]') : null;
  if (b) b.click();
}

function maxLabelFrom(btn) {
  const restoreIcon = btn && btn.querySelector(".restore-icon");
  return (restoreIcon && !restoreIcon.classList.contains("hidden"))
    ? "缩回原始大小" : "放大到整个页面";
}

function floatTargetFrom(head) {
  if (!head) return null;
  const mask = head.closest ? head.closest(".mol-mask") : null;
  if (mask) {
    const win = mask.querySelector(".mol-win");
    const kind = mask.dataset.baseId === "molView" ? "structure" : "file";
    const path = kind === "structure"
      ? (MC.sourcePath || state.viewing || "")
      : (state.viewing || "");
    return {
      el: win, hideEl: mask, kind: kind, path: path,
      min: function () { const b = head.querySelector(".min-btn"); if (b) b.click(); },
      max: function () { const b = head.querySelector(".max-btn"); if (b) b.click(); },
      maxLabel: function () { return maxLabelFrom(head.querySelector(".max-btn")); },
      restore: function () { const b = head.querySelector(".restore-btn"); if (b) b.click(); }
    };
  }
  const wrap = head.closest ? head.closest(".term-wrap") : null;
  if (wrap) {
    return {
      el: wrap, kind: "terminal", path: "",
      min: function () { clickFloatAct(head, "term", "min"); },
      max: function () { clickFloatAct(head, "term", "max"); },
      maxLabel: function () { return maxLabelFrom(head.querySelector('button[data-term-act="max"]')); },
      restore: function () { clickFloatAct(head, "term", "restore"); }
    };
  }
  const br = head.closest ? head.closest("#browser") : null;
  if (br) {
    return {
      el: br, kind: "browser", path: "",
      min: function () { clickFloatAct(head, "browser", "min"); },
      max: function () { clickFloatAct(head, "browser", "max"); },
      maxLabel: function () { return maxLabelFrom(head.querySelector('button[data-browser-act="max"]')); },
      restore: function () { clickFloatAct(head, "browser", "restore"); }
    };
  }
  return null;
}

// 打开独立浏览器窗口；每个浮窗都是同一浏览器里新开的一个普通页面，按 URL 参数只显示对应面板。
function openDetachedUrl(kind, path, geom) {
  let qs = "detach=" + encodeURIComponent(kind) +
           (path ? "&path=" + encodeURIComponent(path) : "") +
           "&vid=" + Date.now().toString(36);
  const token = new URLSearchParams(location.search).get("t");
  if (token) qs += "&t=" + encodeURIComponent(token);
  const g = geom || {};
  const areaX = (typeof screen !== "undefined" && screen.availLeft != null) ? screen.availLeft : 0;
  const areaY = (typeof screen !== "undefined" && screen.availTop != null) ? screen.availTop : 0;
  const sw = (typeof screen !== "undefined" && screen.availWidth) || 1280;
  const sh = (typeof screen !== "undefined" && screen.availHeight) || 800;
  // window.open 的 width/height 指内容区；浏览器还要加窗口边框、标题栏/标签栏，
  // 部分浏览器（Edge/火狐）即使声明 popup 也仍显示地址栏，chrome 实际高达 ~140px。
  // 之前只预留 chromeW=24/chromeH=92，浮窗若接近全屏，加上 chrome 后整个窗口
  // 就会超出屏幕，左右和底端被切掉。这里按最大 chrome 预留并留安全边距。
  const chromeW = 40, chromeH = 150, edgePad = 12;
  const maxW = Math.max(420, sw - chromeW - edgePad * 2);
  const maxH = Math.max(320, sh - chromeH - edgePad * 2);
  const w = Math.min(Math.max(460, g.w || 900), maxW);
  const h = Math.min(Math.max(360, g.h || 680), maxH);
  // left/top 相对屏幕可用区，钳制到「可用区右/下边界 - 窗口外框宽/高」之内。
  const maxLeft = areaX + Math.max(0, sw - w - chromeW);
  const maxTop = areaY + Math.max(0, sh - h - chromeH);
  let left = Math.min(Math.max(areaX + edgePad, (g.left != null ? g.left : areaX + 100)), maxLeft);
  let top = Math.min(Math.max(areaY + edgePad, (g.top != null ? g.top : areaY + 80)), maxTop);
  // popup/location=no 让脱离窗不显示地址栏与标签栏，避免顶部那条浏览器黑线；
  // 不支持的浏览器会退化为普通小窗，功能不受影响。
  const popup = window.open(location.pathname + "?" + qs, "_blank",
    "popup=yes,location=no,toolbar=no,menubar=no,status=no," +
    "width=" + Math.round(w) + ",height=" + Math.round(h) +
    ",left=" + Math.round(left) + ",top=" + Math.round(top));
  if (!popup) { toast(tx("浏览器阻止了弹出窗口，请允许后重试"), true); return null; }
  popup.focus();
  return popup;
}

var _detachViewWindows = {};

// 目录面板脱离后，点开的结构/图片/文本在独立窗口显示；已有同类窗口就复用，避免整页重载。
function openDetachedEntry(kind, path) {
  const rec = _detachViewWindows[kind];
  if (rec && rec.win && !rec.win.closed) {
    try {
      rec.win.postMessage({ type: "mcta-detach-open", kind: kind, path: path }, location.origin);
      rec.win.focus();
      return;
    } catch (e) { /* 无法通信则新建 */ }
  }
  const popup = openDetachedUrl(kind, path);
  if (!popup) return;
  _detachViewWindows[kind] = { win: popup };
  try {
    popup.addEventListener("beforeunload", function () { delete _detachViewWindows[kind]; });
  } catch (e) { /* 忽略 */ }
  toast(tx("已脱离页面显示"));
}

window.addEventListener("message", function (e) {
  if (e.origin !== location.origin) return;
  const d = e.data;
  if (!d || d.type !== "mcta-detach-open" || !d.path) return;
  if (d.kind === "structure" && typeof openStructure === "function") openStructure(d.path);
  else if (d.kind === "file" && typeof openFile === "function") openFile(d.path, false);
});

function openDetachedFloat(t) {
  if (!t || !t.el) return;
  const key = detachKey(t.kind, t.path);
  const old = _mctaDetached[key];
  if (old && old.win && !old.win.closed) { old.win.focus(); return; }
  const r = t.el.getBoundingClientRect ? t.el.getBoundingClientRect() : null;
  const geom = {
    w: Math.max(460, Math.round((r && r.width) || 760)),
    h: Math.max(360, Math.round((r && r.height) || 540)),
    left: Math.max(0, Math.round((r && r.left) || 80)),
    top: Math.max(0, Math.round((r && r.top) || 80))
  };
  const popup = openDetachedUrl(t.kind, t.path, geom);
  if (!popup) return;
  const rec = { win: popup, target: t };
  _mctaDetached[key] = rec;
  const hideEl = t.hideEl || t.el;
  hideEl.classList.add("detached-hidden");
  const restore = function () {
    if (rec._restored) return;
    rec._restored = true;
    if (_mctaDetached[key] === rec) delete _mctaDetached[key];
    clearInterval(rec.poll);
    // 终端、目录（文件页面）脱离窗关闭后仍还原到主页面显示。
    if (t.kind === "terminal" || t.kind === "browser") {
      hideEl.classList.remove("detached-hidden");
      return;
    }
    // 结构、文件（文本/图片/PDF/md/json 等）脱离窗关闭后直接关闭，不再显示回主页面。
    // 上面已删除 _mctaDetached[key]，故 close 函数内的 closeDetachedFloat 找不到 rec
    // 会直接返回，不会反向触发本函数，避免递归。
    if (t.kind === "structure") {
      if (typeof closeStructure === "function") closeStructure();
    } else if (t.kind === "file") {
      if (typeof closeQuick === "function") closeQuick();
    }
  };
  rec.restore = restore;
  try { popup.addEventListener("beforeunload", restore); } catch (e) { /* 忽略 */ }
  rec.poll = setInterval(function () {
    if (!popup || popup.closed) { clearInterval(rec.poll); restore(); }
  }, 600);
  toast(tx("已脱离页面显示"));
}

function closeDetachedFloat(t, silent) {
  if (!t) return;
  const key = detachKey(t.kind, t.path);
  const rec = _mctaDetached[key];
  if (!rec) { if (!silent) toast(tx("当前没有独立窗口"), true); return; }
  try { rec.win.close(); } catch (e) { /* 忽略 */ }
  clearInterval(rec.poll);
  rec.restore();
  toast(tx("已返回页面显示"));
}

function returnToMainWindow() {
  try { window.top.close(); } catch (e) { location.href = location.pathname; }
}

function hideWinTopMenu() {
  const menu = $("winTopMenu");
  if (!menu || menu.classList.contains("hidden")) return;
  if (winPopoverSupported(menu) && menu.matches(":popover-open")) {
    try { menu.hidePopover(); } catch (e) { /* 忽略 */ }
  }
  menu.classList.add("hidden");
}

// 右键下拉框使用 Popover API 定位到鼠标旁；独立窗口才真正脱离浏览器范围。
function showWinTopMenu(head, x, y) {
  const menu = $("winTopMenu");
  const t = floatTargetFrom(head);
  if (!menu || !t) return;
  hideWinTopMenu();
  const items = [];
  if (isDetachedFrame()) {
    items.push([tx("返回主页面"), returnToMainWindow]);
  } else {
    items.push([tx("最小化"), t.min]);
    items.push([tx(typeof t.maxLabel === "function" ? t.maxLabel() : "放大到整个页面"), t.max]);
    items.push([tx("还原"), t.restore]);
    items.push([tx("脱离页面显示"), function () { openDetachedFloat(t); }]);
  }
  menu.innerHTML = "";
  items.forEach(function (item) {
    const btn = document.createElement("button");
    btn.type = "button";
    btn.textContent = item[0];
    btn.onclick = function () { hideWinTopMenu(); item[1](); };
    menu.appendChild(btn);
  });
  menu.style.left = "0px";
  menu.style.top = "0px";
  menu.classList.remove("hidden");
  if (winPopoverSupported(menu)) {
    if (!menu.hasAttribute("popover")) menu.setAttribute("popover", "manual");
    try { menu.showPopover(); } catch (e) { /* 忽略 */ }
  }
  const rect = menu.getBoundingClientRect();
  const mw = rect.width || 160;
  const mh = rect.height || 160;
  const pad = 6;
  let px = x + 4;
  let py = y + 4;
  // 紧贴右键位置；空间不足时向鼠标上方/左侧翻转，再夹取在视口内。
  if (px + mw + pad > window.innerWidth) px = x - mw - 4;
  if (py + mh + pad > window.innerHeight) py = y - mh - 4;
  px = Math.max(pad, Math.min(px, Math.max(pad, window.innerWidth - mw - pad)));
  py = Math.max(pad, Math.min(py, Math.max(pad, window.innerHeight - mh - pad)));
  menu.style.left = Math.round(px) + "px";
  menu.style.top = Math.round(py) + "px";
}

document.addEventListener("pointerdown", function (e) {
  const menu = $("winTopMenu");
  if (!menu || menu.classList.contains("hidden")) return;
  if (e.target && e.target.closest && e.target.closest("#winTopMenu")) return;
  hideWinTopMenu();
}, true);
window.addEventListener("blur", hideWinTopMenu);

function defaultAction(entry, anchor) {
  if (entry.dir) { load(entry.path); return; }
  if (entry.kind === "structure") { openStructure(entry.path, anchor); return; }
  openFile(entry.path, true, anchor);
}

function bindEntry(el, entry) {
  // 目录项支持长按与右键菜单；单击进入目录/打开文件
  let pressTimer = null;
  let pressX = 0;
  let pressY = 0;
  let longPressed = false;
  let rightClicked = false;

  function clearPress() {
    if (pressTimer) { clearTimeout(pressTimer); pressTimer = null; }
  }

  el.addEventListener("contextmenu", function (event) {
    event.preventDefault();
    event.stopPropagation();
    rightClicked = true;
    longPressed = false;
    clearPress();
    openMenu(entry, event.clientX, event.clientY);
  });
  el.addEventListener("pointerdown", function (event) {
    if (event.button !== 0) return;
    rightClicked = false;
    pressX = event.clientX;
    pressY = event.clientY;
    longPressed = false;
    clearPress();
    pressTimer = setTimeout(function () {
      pressTimer = null;
      longPressed = true;
    }, 550);
  });
  el.addEventListener("pointermove", function (event) {
    if (!pressTimer) return;
    if (Math.abs(event.clientX - pressX) > 8 || Math.abs(event.clientY - pressY) > 8) clearPress();
  });
  el.addEventListener("pointerup", function (event) {
    const held = longPressed;
    clearPress();
    if (held) {
      openMenu(entry, pressX, pressY);
      event.preventDefault();
    }
  });
  el.addEventListener("pointercancel", function () {
    longPressed = false;
    clearPress();
  });
  el.addEventListener("pointerleave", clearPress);
  el.addEventListener("click", function (event) {
    if (longPressed || rightClicked) {
      longPressed = false;
      rightClicked = false;
      event.stopImmediatePropagation();
      event.preventDefault();
      return;
    }
    defaultAction(entry, el);
  });
}

async function openFile(path, fromClick, anchor) {
  if (typeof isDetachedBrowser === "function" && isDetachedBrowser()) {
    openDetachedEntry("file", path);
    return;
  }
  try {
    const data = await api("/api/file?path=" + q(path));
    if (["text", "largeText", "hex", "image", "pdf", "media"].indexOf(data.kind) >= 0) {
      openQuick(path, data);
      return;
    }
    toast(fromClick ? "该文件无法预览，长按可选择下载" : "该文件为二进制，无法在窗口中打开", true, anchor);
  } catch (err) {
    toast(err.message, true, anchor);
  }
}

/* ---- 侧栏终端字符雨特效 ---- */
(function () {
  const box = $("termBox");
  const canvas = $("termRain");
  if (!box || !canvas) return;
  const ctx = canvas.getContext("2d");
  let raf = null, active = false, visible = true, last = 0, step = null;
  let paused = false, resizeTimer = null, lastTick = 0, disabled = false;

  function setup() {
    // 高分屏画布像素翻倍是卡顿来源之一，上限压到 1.5。
    const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
    const w = canvas.clientWidth;
    const h = canvas.clientHeight;
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const chars = "アイウエオカキクケコサシスセソタチツテトナニヌネノハヒフヘホマミムメモヤユヨラリルレロワヲン0123456789=<>+-*/|\#@$%&";
    const fontSize = 13;
    const cols = Math.floor(w / fontSize);
    const drops = new Array(cols).fill(1).map(() => Math.random() * -20);
    return function () {
      ctx.fillStyle = "rgba(16, 21, 29, 0.09)";
      ctx.fillRect(0, 0, w, h);
      ctx.font = fontSize + "px ui-monospace, Menlo, Consolas, monospace";
      for (let i = 0; i < cols; i++) {
        const ch = chars[Math.floor(Math.random() * chars.length)];
        ctx.fillStyle = "rgba(126, 231, 135, 0.85)";
        ctx.fillText(ch, i * fontSize, drops[i] * fontSize);
        if (drops[i] * fontSize > h && Math.random() > 0.975) drops[i] = 0;
        drops[i]++;
      }
    };
  }

  function canRun() {
    // 字符雨只在侧栏终端显示；浮窗（含最小化停靠）不呈现。
    // 不再用 elementFromPoint 做遮挡检测：它会强制同步布局，在滚动/浮层堆叠时
    // 反复触发布局抖动，是卡顿主因。可见性改由 IntersectionObserver + 浮窗状态
    // + document.hidden + 交互暂停统一表达，覆盖/LICENSE 浮层下照常运行。
    const wrap = box.closest(".term-wrap");
    if (wrap && wrap.classList.contains("floating")) return false;
    // 用户执行过一次命令后永久关闭；页面目录点击产生的自动 cd 不走这条路径。
    if (disabled) return false;
    return !paused && !document.hidden && visible;
  }

  function frame(ts) {
    if (!active) return;
    if (!last || ts - last >= 60) {
      last = ts;
      try { step(); lastTick = Date.now(); }
      catch (err) { stop(); lastTick = 0; return; } // 绘制异常后停止，不再往下排队 RAF
    }
    raf = requestAnimationFrame(frame);
  }

  function start() {
    if (active || !canRun()) return;
    let next;
    try { next = setup(); } catch (err) { return; }
    step = next;
    active = true;
    canvas.style.opacity = "";
    last = 0;
    lastTick = Date.now();
    raf = requestAnimationFrame(frame);
  }

  function stop() {
    active = false;
    canvas.style.opacity = "0";
    if (raf) { cancelAnimationFrame(raf); raf = null; }
  }

  // 卡死自恢复：RAF 停摆、绘制抛错、暂停标记残留时强制重建。
  function kick() {
    stop();
    lastTick = 0;
    start();
  }
  setInterval(function () {
    const now = Date.now();
    if (disabled) { stop(); return; }
    if (!canRun()) {
      if (paused && !resizeTimer) paused = false; // 暂停定时器丢失时解除卡住的暂停
      return;
    }
    if (!active || !lastTick || now - lastTick > 1500) kick();
  }, 1000);

  function syncRain() { if (canRun()) start(); else stop(); }
  // 全局 pointer/scroll 高频事件节流：避免每次事件都 setState 造成抖动。
  let rainSyncTimer = null;
  function scheduleSync() {
    if (rainSyncTimer) return;
    rainSyncTimer = setTimeout(function () { rainSyncTimer = null; syncRain(); }, 120);
  }
  ["pointerdown", "click", "scroll"].forEach(function (evt) {
    document.addEventListener(evt, scheduleSync, true);
  });
  document.addEventListener("visibilitychange", function () {
    if (document.hidden) stop(); else start();
  });
  if ("IntersectionObserver" in window) {
    new IntersectionObserver(function (entries) {
      visible = entries[0].isIntersecting;
      if (visible) start(); else stop();
    }, { threshold: 0.01 }).observe(box);
  }
  // 统一暂停入口：模式切换、浮窗缩放、页面缩放、终端交互都走这里；结束后按当前终端尺寸重建。
  function pauseRain(ms) {
    const wait = typeof ms === "number" && ms > 0 ? ms : 180;
    paused = true;
    stop();
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(function () {
      resizeTimer = null;
      paused = false;
      start();
    }, wait);
  }
  function pauseRainForResize() { pauseRain(180); }
  // 用户真正输入并回车执行过命令后关闭字符雨；目录点击触发的自动 cd 不会调用这里。
  function disableRain() {
    if (disabled) return;
    disabled = true;
    clearTimeout(resizeTimer);
    resizeTimer = null;
    paused = false;
    stop();
  }
  window.addEventListener("resize", pauseRainForResize);
  if ("ResizeObserver" in window) {
    let roFirst = true;
    new ResizeObserver(function () {
      if (roFirst) { roFirst = false; return; }
      pauseRainForResize();
    }).observe(box);
  }
  // 鼠标选择、键盘输入期间暂停字符雨，停止操作后自动恢复。
  box.addEventListener("pointerdown", function () { pauseRain(500); }, true);
  box.addEventListener("pointermove", function (e) { if (e.buttons) pauseRain(500); }, true);
  box.addEventListener("pointerup", function () { pauseRain(500); }, true);
  box.addEventListener("keydown", function () { pauseRain(500); }, true);
  box.addEventListener("input", function () { pauseRain(500); }, true);
  start();
  window.__mctaRainPause = function (ms) { pauseRain(ms); };
  window.__mctaRainResize = function () { pauseRain(180); };
  window.__mctaRainDisable = disableRain;
  window.__mctaRainKick = kick;
  window.__mctaRainState = function () {
    return { active: active, paused: paused, disabled: disabled, lastTick: lastTick, canRun: canRun() };
  };
})();

function legacyCopyText(text) {
  const active = document.activeElement;
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.setAttribute("readonly", "");
  ta.style.cssText = "position:fixed;top:-1000px;opacity:0";
  document.body.appendChild(ta);
  ta.select();
  let ok = false;
  try { ok = document.execCommand("copy"); } catch (err) { ok = false; }
  ta.remove();
  if (active && active.focus) {
    try { active.focus(); } catch (err) { /* 忽略 */ }
  }
  return ok;
}

function termCellSize() {
  // 用 xterm 自己测得的单元格尺寸，避免硬编码字符宽高导致右侧/底端留下空隙。
  if (state.term && state.term._core && state.term._core._renderService) {
    const d = state.term._core._renderService.dimensions;
    if (d && d.css && d.css.cell && d.css.cell.width > 0 && d.css.cell.height > 0) {
      return {w: d.css.cell.width, h: d.css.cell.height};
    }
  }
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d");
  ctx.font = '13px ui-monospace, Consolas, "Courier New", monospace';
  return {w: ctx.measureText("M").width || 8.2, h: 15.6};
}

function termPadding(box) {
  const cs = window.getComputedStyle(box);
  return {
    x: (parseFloat(cs.paddingLeft) || 0) + (parseFloat(cs.paddingRight) || 0),
    y: (parseFloat(cs.paddingTop) || 0) + (parseFloat(cs.paddingBottom) || 0)
  };
}

function termViewport() {
  if (!state.term || !state.term.element) return null;
  return state.term.element.querySelector(".xterm-viewport");
}

function termScrollbarWidth() {
  const vp = termViewport();
  if (vp && vp.offsetWidth > vp.clientWidth) return vp.offsetWidth - vp.clientWidth;
  // 首次渲染还没有 viewport 时按 16px 滚动条兜底（与 app.css 一致）。
  return 16;
}

function termSize() {
  const box = $("termBox");
  const pad = termPadding(box);
  const cell = termCellSize();
  // 视口占满内容区，滚动条在右边缘；列数按「去掉滚动条后的可用宽度」算，
  // 否则字符会压到滚动条下面导致它无法拖动。
  const sb = termScrollbarWidth();
  const cols = Math.max(20, Math.floor((box.clientWidth - pad.x - sb) / cell.w));
  const rows = Math.max(10, Math.floor((box.clientHeight - pad.y) / cell.h));
  return {cols: cols, rows: rows, cell: cell, sb: sb};
}

// 视口贴右边缘，只把字符网格在可用区域内居中：左右留白相等，
// 右边距是「字符到滚动条」而不是「字符到浮窗边缘」。
function centerTermGrid(size) {
  if (!state.term || !state.term.element) return;
  const box = $("termBox");
  const pad = termPadding(box);
  const el = state.term.element;
  el.style.marginLeft = "0";
  el.style.marginTop = "0";
  el.style.width = "100%";
  el.style.height = "100%";
  const screen = el.querySelector(".xterm-screen");
  if (!screen) return;
  const cell = size.cell || termCellSize();
  const sb = size.sb != null ? size.sb : termScrollbarWidth();
  const availW = Math.max(0, box.clientWidth - pad.x - sb);
  const availH = Math.max(0, box.clientHeight - pad.y);
  const mx = Math.max(0, (availW - size.cols * cell.w) / 2);
  const my = Math.max(0, (availH - size.rows * cell.h) / 2);
  screen.style.marginLeft = mx + "px";
  screen.style.marginTop = my + "px";
}

function fitTerm() {
  if (!state.term) return;
  const next = termSize();
  state.term.resize(next.cols, next.rows);
  centerTermGrid(next);
}

function startTerminal() {
  if (state.term || !state.user || !window.Terminal) return;
  $("termHint").classList.add("hidden");
  const term = new Terminal({
    cursorBlink: true,
    fontSize: 13,
    fontFamily: 'ui-monospace, Consolas, "Courier New", monospace',
    theme: {background: "#10151d", foreground: "#d7deea", cursor: "#7fa8ff", selectionBackground: "#2a3b57"}
  });
  term.open($("termBox"));
  state.term = term;
  fitTerm();

  const termBox = $("termBox");
  termBox.addEventListener("mouseup", function () {
    setTimeout(function () {
      const text = state.term ? state.term.getSelection() : "";
      if (!text) return;
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(function () {
          toast("已复制选中文字");
        }, function () {
          if (legacyCopyText(text)) {
            toast("已复制选中文字");
            if (state.term) state.term.focus();
          }
        });
      } else if (legacyCopyText(text)) {
        toast("已复制选中文字");
        if (state.term) state.term.focus();
      }
    }, 0);
  });
  termBox.addEventListener("contextmenu", function (e) {
    e.preventDefault();
    if (!(navigator.clipboard && navigator.clipboard.readText)) {
      toast("无法读取剪切板", true);
      return;
    }
    navigator.clipboard.readText().then(function (text) {
      if (!text) { toast("剪切板为空"); return; }
      if (state.term.paste) state.term.paste(text);
      else state.term.write(text);
      toast("已粘贴剪切板内容");
    }, function () {
      toast("无法读取剪切板", true);
    });
  }, true);

  let cwdKick = null;
  term.onData(function (data) {
    api("/api/term/input", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({data: b64encode(data), sid: SESSION_ID})
    }).catch(function (err) { toast(err.message, true); });
    if (data.indexOf("\r") >= 0 || data.indexOf("\n") >= 0) {
      // 只有真实终端输入回车才判定为用户执行命令；页面目录跳转走 sendTermCd，不会触发这里。
      if (window.__mctaRainDisable) window.__mctaRainDisable();
      // 用户自己在终端执行了命令：页面不再沿用上次导航的逻辑路径。
      state.pendingTermCwd = null;
      state.lastTermTarget = null;
      clearTimeout(cwdKick);
      cwdKick = setTimeout(syncCwd, 200);
    }
  });

  term.onResize(function (ev) {
    api("/api/term/resize", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({cols: ev.cols, rows: ev.rows, sid: SESSION_ID})
    }).catch(function () { /* 忽略 */ });
  });

  const es = new EventSource("/api/term/stream?cols=" + term.cols + "&rows=" + term.rows + "&sid=" + q(SESSION_ID));
  state.es = es;
  es.onmessage = function (event) {
    if (!event.data) return;
    term.write(b64decode(event.data));
  };
  es.onerror = function () {
    $("termState").textContent = tx("连接中断，正在重试…") + " · " + state.user;
  };
  es.onopen = function () {
    $("termState").textContent = tx("已连接") + " · " + state.user;
  };

  state.cwdTimer = setInterval(syncCwd, 400);
  syncCwd();

  window.addEventListener("resize", function () {
    if (!state.term) return;
    fitTerm();
  });
}

/* ---- 终端浮窗：点击终端顶端栏浮起，可拖动、缩放、停靠、最小化 ---- */
(function initTermFloat() {
  const box = $("termBox");
  const wrap = box ? box.closest(".term-wrap") : null;
  if (!wrap) return;
  const head = wrap.querySelector(".term-head");
  const tools = wrap.querySelector(".term-tools");
  head.addEventListener("contextmenu", function (e) {
    e.preventDefault();
    e.stopPropagation();
    showWinTopMenu(head, e.clientX, e.clientY);
  });
  const handles = wrap.querySelectorAll(".resize-handle");
  const dockParent = wrap.parentNode;
  const dockNext = wrap.nextSibling;
  const UI_KEY = "mcta-term-ui";
  let uiMode = "dock";        // 'dock' | 'float'
  let maximized = false;
  let minimized = false;
  let prevRect = null;
  let drag = null;
  let resize = null;
  let uiState = {};

  try { uiState = JSON.parse(localStorage.getItem(UI_KEY) || "{}") || {}; }
  catch (e) { uiState = {}; }

  function saveUI(patch) {
    Object.keys(patch).forEach(function (k) { uiState[k] = patch[k]; });
    try { localStorage.setItem(UI_KEY, JSON.stringify(uiState)); } catch (e) { /* 忽略 */ }
  }

  function currentRect() {
    const r = wrap.getBoundingClientRect();
    return { x: r.left, y: r.top, w: r.width, h: r.height };
  }

  // 最小高度与侧栏终端一致，缩得太小时边框会比 xterm 字符显示区还小。
  function minTermHeight() {
    let n = 0;
    try { n = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--term-side-h")); }
    catch (err) { /* 忽略 */ }
    return Number.isFinite(n) && n > 0 ? n : 310;
  }
  const MIN_W = 260, MIN_H = minTermHeight();

  function clampRect(r) {
    const maxW = Math.max(MIN_W, window.innerWidth);
    const maxH = Math.max(MIN_H, window.innerHeight);
    r.w = Math.min(Math.max(MIN_W, r.w || 520), maxW);
    r.h = Math.min(Math.max(MIN_H, r.h || 380), maxH);
    // 约束顶栏边沿的中心点：顶栏上边沿中心 (x+w/2, y) 与下边沿中心 (x+w/2, y+HEAD)
    // 都必须留在页面内。水平按中心点，垂直上边沿>=0、下边沿<=innerHeight。
    const HEAD = 44;
    r.x = Math.min(Math.max(-r.w / 2, r.x || 0), window.innerWidth - r.w / 2);
    r.y = Math.min(Math.max(0, r.y || 0), Math.max(0, window.innerHeight - HEAD));
    return r;
  }

  function applyRect(r) {
    wrap.style.left = Math.round(r.x) + "px";
    wrap.style.top = Math.round(r.y) + "px";
    wrap.style.width = Math.round(r.w) + "px";
    wrap.style.height = Math.round(r.h) + "px";
  }

  function maxRect() {
    // 最大化/分屏：四边都紧贴页面边缘，不留空隙。
    return { x: 0, y: 0, w: window.innerWidth, h: window.innerHeight };
  }

  function defaultRect() {
    // 与目录浮窗初始大小一致：宽度上限 560、高度撑满页面（上下各留 4px）。
    // 区别仅在贴左边缘（左边距 4px），对应目录浮窗的贴右边缘。
    const w = Math.min(560, Math.max(MIN_W, window.innerWidth - 24));
    const h = Math.max(MIN_H, window.innerHeight - 8);
    return clampRect({ x: 4, y: 4, w: w, h: h });
  }

  function floatAt(rect) {
    if (uiMode !== "float") {
      document.body.appendChild(wrap);
      wrap.classList.add("floating");
      uiMode = "float";
    }
    wrap.classList.remove("win-min");
    markTopSnap(wrap, false);
    minDockRemove(wrap);
    layoutMinDock(); // 终端离开停靠栏后，其余图标自动左移补位
    bringFloatToFront(wrap);
    applyRect(clampRect({ x: rect.x, y: rect.y, w: rect.w, h: rect.h }));
    maximized = false;
    minimized = false;
    prevRect = null;
    showHandles(true);
    syncTools();
    scheduleFit();
  }

  function dock() {
    if (uiMode !== "float") return;
    wrap.classList.remove("floating", "win-min");
    markTopSnap(wrap, false);
    minDockRemove(wrap);
    layoutMinDock(); // 终端离开停靠栏后，其余图标自动补位
    wrap.style.left = wrap.style.top = wrap.style.width = wrap.style.height = "";
    wrap.style.zIndex = "";
    showHandles(false);
    dockParent.insertBefore(wrap, dockNext && dockNext.parentNode === dockParent ? dockNext : null);
    uiMode = "dock";
    maximized = false;
    minimized = false;
    prevRect = null;
    saveUI({ mode: "dock", x: null, y: null, w: null, h: null, max: false, restore: null });
    syncTools();
    scheduleFit();
  }

  function minimizeWin() {
    if (uiMode !== "float" || minimized) return;
    // 最小化前记录当前几何，供还原时恢复；最大化态先还原到之前的尺寸再记录。
    let r = currentRect();
    if (maximized && prevRect) {
      applyRect(prevRect);
      r = currentRect();
    }
    minimized = true;
    maximized = false;
    prevRect = null;
    wrap.classList.add("win-min");
    showHandles(false);
    minDockAdd(wrap);
    bringFloatToFront(wrap);
    layoutMinDock();
    saveUI({ mode: "float", min: true, x: r.x, y: r.y, w: r.w, h: r.h, max: false, restore: null });
    syncTools();
    scheduleFit();
  }

  function restoreWin() {
    if (uiMode !== "float") { floatAt(uiState.w ? uiState : defaultRect()); return; }
    if (!minimized) { resetToDefault(); return; }
    minimized = false;
    wrap.classList.remove("win-min");
    minDockRemove(wrap);
    const saved = (typeof uiState.w === "number" && uiState.w > 0)
      ? { x: uiState.x, y: uiState.y, w: uiState.w, h: uiState.h } : null;
    floatAt(saved || defaultRect());
    saveUI({ min: false });
    layoutMinDock();
  }

  function resetToDefault() {
    floatAt(defaultRect());
  }

  function scheduleFit() {
    // 侧栏/浮窗切换、最小化还原、浮窗缩放结束后都要按新尺寸重建字符雨。
    if (window.__mctaRainPause) window.__mctaRainPause(180);
    requestAnimationFrame(function () {
      fitTerm();
      if (window.__mctaRainResize) window.__mctaRainResize();
    });
  }

  function syncTools() {
    if (tools) {
      const labels = {
        min: tx("最小化"),
        restore: tx("还原"),
        max: maximized ? tx("缩回原始大小") : tx("放大到整个页面"),
        dock: tx("还原到侧栏")
      };
      tools.querySelectorAll("button[data-term-act]").forEach(function (b) {
        const label = labels[b.getAttribute("data-term-act")];
        if (!label) return;
        b.title = label;
        b.setAttribute("aria-label", label);
      });
      // 最大化按钮与文件浮窗同款：⬀/⬃ 双图标切换
      const maxBtn = tools.querySelector('button[data-term-act="max"]');
      if (maxBtn) setModalMaxButton(maxBtn, maximized);
    }
    // 提示只挂在终端顶栏：悬停终端内部不再出现“点击终端顶端栏可浮动为小窗口”。
    if (wrap) wrap.title = "";
    if (head) head.title = uiMode === "float" ? "" : tx("点击终端顶端栏可浮动为小窗口");
  }

  function showHandles(show) {
    const display = show ? "block" : "none";
    handles.forEach(function (h) { h.style.display = display; });
  }

  function persistRect() {
    if (uiMode !== "float" || minimized) return;
    const r = currentRect();
    saveUI({
      mode: "float", min: false, x: r.x, y: r.y, w: r.w, h: r.h,
      max: maximized, restore: maximized ? prevRect : null
    });
  }

  function toggleMax() {
    if (uiMode !== "float") return;
    if (minimized) restoreWin();
    if (maximized) {
      maximized = false;
      if (prevRect) applyRect(clampRect(prevRect));
      prevRect = null;
    } else {
      prevRect = currentRect();
      maximized = true;
      applyRect(maxRect());
    }
    persistRect();
    syncTools();
    scheduleFit();
  }

  if (tools) {
    tools.addEventListener("click", function (e) {
      const btn = e.target.closest("button[data-term-act]");
      if (!btn) return;
      e.stopPropagation();
      const act = btn.getAttribute("data-term-act");
      if (act === "dock") { if (uiMode === "float") dock(); return; }
      if (uiMode !== "float") floatAt(uiState.w ? uiState : defaultRect());
      if (act === "max") { toggleMax(); return; }
      if (act === "min") { minimizeWin(); return; }
      if (act === "restore") { restoreWin(); return; }
    });
  }

  if (head) {
    head.addEventListener("pointerdown", function (e) {
      if (e.button !== 0) return; // 右键交给 contextmenu；停靠态移动 DOM 会让菜单失效
      if (e.target.closest("button") || minimized) return;
      if (uiMode !== "float") floatAt(uiState.w ? uiState : defaultRect());
      const r = currentRect();
      drag = { dx: e.clientX - r.x, dy: e.clientY - r.y, w: r.w, h: r.h, id: e.pointerId };
      try { head.setPointerCapture(e.pointerId); } catch (err) { /* 忽略 */ }
      wrap.classList.add("dragging");
    });
    head.addEventListener("pointermove", function (e) {
      if (!drag) return;
      e.preventDefault();
      const raw = { x: e.clientX - drag.dx, y: e.clientY - drag.dy, w: drag.w, h: drag.h };
      const r = clampRect(raw);
      if (raw.y <= (drag.snap ? TOP_SNAP_HYST : TOP_SNAP_Y)) {
        if (!drag.snap) drag.prev = { w: r.w, h: r.h };
        drag.snap = true;
        const snapped = topSnapRect(r);
        drag.w = snapped.w;
        drag.h = snapped.h;
        applyRect(snapped);
        markTopSnap(wrap, true);
      } else {
        if (drag.snap && drag.prev) { drag.w = drag.prev.w; drag.h = drag.prev.h; }
        drag.snap = false;
        markTopSnap(wrap, false);
        applyRect(clampRect({ x: e.clientX - drag.dx, y: raw.y, w: drag.w, h: drag.h }));
      }
      maximized = false;
    });
    const endDrag = function () {
      if (!drag) return;
      try { head.releasePointerCapture(drag.id); } catch (err) { /* 忽略 */ }
      drag = null;
      wrap.classList.remove("dragging");
      persistRect();
      syncTools();
      // 拖到顶端吸附半屏后几何已改变，必须重算 xterm 行列，
      // 否则仍按浮窗初始高度渲染，字符只占屏幕上半部分。
      scheduleFit();
    };
    head.addEventListener("pointerup", endDrag);
    head.addEventListener("pointercancel", endDrag);
    // 最小化态点击顶栏文字还原（跳过按钮）
    head.addEventListener("click", function (e) {
      if (!minimized || e.target.closest("button")) return;
      e.stopPropagation();
      restoreWin();
    });
    // 双击顶栏：最大化 / 再次双击还原（跳过按钮；最小化态交给单击还原）
    head.addEventListener("dblclick", function (e) {
      if (e.target.closest("button")) return;
      if (minimized) restoreWin();
      if (uiMode !== "float") floatAt(uiState.w ? uiState : defaultRect());
      e.preventDefault();
      e.stopPropagation();
      toggleMax();
    });
  }

  handles.forEach(function (h) {
    h.addEventListener("pointerdown", function (e) {
      e.stopPropagation();
      if (window.__mctaRainPause) window.__mctaRainPause(300);
      maximized = false; prevRect = null;
      markTopSnap(wrap, false);
      const r = currentRect();
      const cls = h.className;
      let sx = e.clientX, sy = e.clientY;
      resize = {
        startX: sx, startY: sy,
        x: r.x, y: r.y, w: r.w, h: r.h,
        edgeT: cls.indexOf("rh-t") >= 0 && cls.indexOf("rh-tr") < 0 && cls.indexOf("rh-tl") < 0,
        edgeB: cls.indexOf("rh-b") >= 0 && cls.indexOf("rh-br") < 0 && cls.indexOf("rh-bl") < 0,
        edgeL: cls.indexOf("rh-l") >= 0 && cls.indexOf("rh-tl") < 0 && cls.indexOf("rh-bl") < 0,
        edgeR: cls.indexOf("rh-r") >= 0 && cls.indexOf("rh-tr") < 0 && cls.indexOf("rh-br") < 0,
        cornerTL: cls.indexOf("rh-tl") >= 0,
        cornerTR: cls.indexOf("rh-tr") >= 0,
        cornerBL: cls.indexOf("rh-bl") >= 0,
        cornerBR: cls.indexOf("rh-br") >= 0,
        id: e.pointerId
      };
      try { h.setPointerCapture(e.pointerId); } catch (err) { /* 忽略 */ }
      wrap.classList.add("dragging");
    });
    h.addEventListener("pointermove", function (e) {
      if (!resize) return;
      e.preventDefault();
      if (window.__mctaRainPause) window.__mctaRainPause(300);
      const dx = e.clientX - resize.startX;
      const dy = e.clientY - resize.startY;
      let x = resize.x, y = resize.y, w = resize.w, h = resize.h;
      if (resize.edgeR || resize.cornerTR || resize.cornerBR) w = resize.w + dx;
      if (resize.edgeL || resize.cornerTL || resize.cornerBL) { w = Math.max(MIN_W, resize.w - dx); x = resize.x + (resize.w - w); }
      if (resize.edgeB || resize.cornerBL || resize.cornerBR) h = resize.h + dy;
      if (resize.edgeT || resize.cornerTL || resize.cornerTR) { h = Math.max(MIN_H, resize.h - dy); y = resize.y + (resize.h - h); }
      const r = clampRect({ x: x, y: y, w: w, h: h });
      wrap.style.left = Math.round(r.x) + "px";
      wrap.style.top = Math.round(r.y) + "px";
      wrap.style.width = Math.round(r.w) + "px";
      wrap.style.height = Math.round(r.h) + "px";
    });
    const endResize = function () {
      if (!resize) return;
      try { h.releasePointerCapture(resize.id); } catch (err) { /* 忽略 */ }
      resize = null;
      wrap.classList.remove("dragging");
      persistRect();
      scheduleFit();
    };
    h.addEventListener("pointerup", endResize);
    h.addEventListener("pointercancel", endResize);
  });

  window.addEventListener("resize", function () {
    if (uiMode !== "float") return;
    if (maximized) applyRect(maxRect());
    else applyRect(clampRect(currentRect()));
    scheduleFit();
  });

  syncTools();
  if (uiState.mode === "float") {
    const saved = {
      x: typeof uiState.x === "number" ? uiState.x : window.innerWidth - 580,
      y: typeof uiState.y === "number" ? uiState.y : window.innerHeight - 460,
      w: uiState.w || 560,
      h: uiState.h || 420
    };
    if (uiState.min) {
      // 上次停靠在最小化栏：浮起后立即转为最小化并重新加入停靠栏。
      floatAt(saved);
      minimizeWin();
    } else {
      floatAt(saved);
      if (uiState.max) {
        maximized = true;
        prevRect = uiState.restore || null;
        applyRect(maxRect());
        syncTools();
        scheduleFit();
      }
    }
  }
})();

function applyInfo(info) {
  state.user = info.user;
  state.root = info.root;
  $("rootPath").textContent = info.root;
  $("rootLabel").textContent = tx("运行目录");
  $("authText").textContent = info.user;
  $("termState").textContent = tx("连接中…") + " · " + info.user;
  initJobsFloat(info);
}

/* ---- 右上角贴边、可拖动的超算作业状态浮窗（仅检测到 Slurm 调度器时启用） ---- */
let jobsTimer = null;
let jobsBusy = false;
let jobsHpc = false;
let jobsRetryTimer = null;
let jobsPos = null;
let jobsDragMoved = false;
let jobsBound = false;
let lastJobs = [];

function applyJobsPos(el) {
  const p = jobsPos || { left: "auto", top: "0px", right: "0px", bottom: "auto" };
  el.style.left = p.left;
  el.style.top = p.top;
  el.style.right = p.right;
  el.style.bottom = p.bottom;
}

// 拖动松手时吸附到最近的屏幕边缘（24px 内），实现贴边停放。
function snapJobsFloat(el) {
  const r = el.getBoundingClientRect();
  const vw = window.innerWidth, vh = window.innerHeight, snap = 24;
  const left = Math.round(r.left), top = Math.round(r.top);
  const rightGap = Math.round(vw - r.right), bottomGap = Math.round(vh - r.bottom);
  const pos = { left: "auto", top: "auto", right: "auto", bottom: "auto" };
  if (left <= snap) pos.left = "0px";
  else if (rightGap <= snap) pos.right = "0px";
  else pos.left = left + "px";
  if (top <= snap) pos.top = "0px";
  else if (bottomGap <= snap) pos.bottom = "0px";
  else pos.top = top + "px";
  jobsPos = pos;
  applyJobsPos(el);
}

function bindJobsDrag(el, head) {
  head.addEventListener("pointerdown", function (ev) {
    if (ev.button !== 0 || ev.target.closest(".jf-btn")) return;
    const r = el.getBoundingClientRect();
    const start = { x: ev.clientX, y: ev.clientY, left: r.left, top: r.top,
                    w: r.width, h: r.height };
    let moved = false;
    function onMove(mv) {
      const dx = mv.clientX - start.x, dy = mv.clientY - start.y;
      if (!moved && (Math.abs(dx) > 3 || Math.abs(dy) > 3)) {
        moved = true;
        el.classList.add("dragging");
      }
      if (!moved) return;
      const maxL = Math.max(0, window.innerWidth - start.w);
      const maxT = Math.max(0, window.innerHeight - start.h);
      el.style.right = "auto";
      el.style.bottom = "auto";
      el.style.left = Math.max(0, Math.min(maxL, start.left + dx)) + "px";
      el.style.top = Math.max(0, Math.min(maxT, start.top + dy)) + "px";
    }
    function onUp() {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      window.removeEventListener("pointercancel", onUp);
      el.classList.remove("dragging");
      if (moved) {
        jobsDragMoved = true;
        snapJobsFloat(el);
        setTimeout(function () { jobsDragMoved = false; }, 50);
      }
    }
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onUp);
  });
}

function showJobsFloat() {
  const el = $("jobsFloat"), restore = $("jfRestore");
  if (!el || !jobsHpc) return;
  el.classList.remove("hidden");
  if (restore) restore.classList.add("hidden");
  renderJobs(lastJobs);
  refreshJobs();
  if (!jobsTimer) jobsTimer = setInterval(refreshJobs, 5000);
}

function hideJobsFloat() {
  const el = $("jobsFloat"), restore = $("jfRestore");
  if (!el) return;
  el.classList.add("hidden");
  // 隐藏后停止轮询 /api/jobs，右上角单击热区负责重新显示。
  if (jobsTimer) { clearInterval(jobsTimer); jobsTimer = null; }
  if (restore) {
    restore.classList.toggle("hidden", !jobsHpc);
    restore.title = tx("单击显示运行中任务");
    restore.setAttribute("aria-label", restore.title);
  }
}

function initJobsFloat(info) {
  const el = $("jobsFloat"), restore = $("jfRestore");
  if (!el) return;
  jobsHpc = !!info.hpc;
  // 旧版本点击 × 会把隐藏状态写进 localStorage，导致之后再打开任何页面都不显示；
  // 这里清理旧标记，浮窗仅在本次页面内隐藏，右上角单击即可恢复。
  try { localStorage.removeItem("mcta-jobs-hidden"); } catch (e) { /* 忽略 */ }
  if (!jobsHpc) {
    el.classList.add("hidden");
    if (restore) restore.classList.add("hidden");
    if (jobsTimer) { clearInterval(jobsTimer); jobsTimer = null; }
    // -R 远端 squeue 探测偶发超时不应让浮窗永久消失，稍后重试一次。
    if (!jobsRetryTimer) {
      jobsRetryTimer = setTimeout(function () {
        jobsRetryTimer = null;
        api("/api/info").then(function (i) {
          if (i.hpc) applyInfo(i);
        }).catch(function () { /* 忽略 */ });
      }, 8000);
    }
    return;
  }
  if (jobsRetryTimer) { clearTimeout(jobsRetryTimer); jobsRetryTimer = null; }
  if (!jobsBound) {
    jobsBound = true;
    const head = $("jfHead"), toggle = $("jfToggle"), close = $("jfClose");
    if (head) {
      bindJobsDrag(el, head);
      head.addEventListener("click", function (ev) {
        if (ev.target.closest(".jf-btn")) return;
        if (jobsDragMoved) { jobsDragMoved = false; return; }
        toggleJobsFloat();
      });
    }
    if (toggle) toggle.onclick = function (ev) { ev.stopPropagation(); toggleJobsFloat(); };
    if (close) close.onclick = function (ev) { ev.stopPropagation(); hideJobsFloat(); };
    if (restore) {
      restore.addEventListener("click", showJobsFloat);
      restore.addEventListener("keydown", function (ev) {
        if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); showJobsFloat(); }
      });
    }
    window.addEventListener("resize", function () {
      if (el.classList.contains("hidden") || el.classList.contains("dragging")) return;
      if (jobsPos && (jobsPos.left !== "auto" || jobsPos.top !== "auto")) snapJobsFloat(el);
    });
  }
  applyJobsPos(el);
  showJobsFloat();
  const btn = $("jfToggle");
  if (btn) {
    const label = tx(el.classList.contains("collapsed") ? "展开" : "折叠");
    btn.title = label;
    btn.setAttribute("aria-label", label);
  }
  const head = $("jfHead");
  if (head) head.title = tx("拖动移动位置，点击折叠");
}

function toggleJobsFloat() {
  const el = $("jobsFloat"), btn = $("jfToggle");
  if (!el) return;
  const collapsed = el.classList.toggle("collapsed");
  if (btn) {
    btn.textContent = collapsed ? "+" : "−";
    const label = tx(collapsed ? "展开" : "折叠");
    btn.title = label;
    btn.setAttribute("aria-label", label);
  }
}

function renderJobs(jobs) {
  const list = $("jfList");
  if (!list) return;
  $("jfTitle").textContent = tx("运行中任务");
  $("jfFoot").textContent = tx("点击任务进入目录");
  $("jfCount").textContent = String(jobs.length);
  $("jfDot").classList.toggle("idle", jobs.length === 0);
  if (!jobs.length) {
    const empty = document.createElement("div");
    empty.className = "jf-empty";
    empty.textContent = tx("暂无运行中任务");
    list.replaceChildren(empty);
    return;
  }
  const frag = document.createDocumentFragment();
  jobs.forEach(function (j) {
    const row = document.createElement("div");
    row.className = "jf-row";
    row.tabIndex = 0;
    row.setAttribute("role", "button");
    row.title = (j.workdir || "") + " · " + j.id;
    row.innerHTML = '<div class="jf-line"><span class="jf-name"></span><span class="jf-state"></span></div>'
      + '<div class="jf-meta"><span class="jf-id"></span><span class="jf-clock"></span><span class="jf-node"></span></div>';
    row.querySelector(".jf-name").textContent = j.name || "";
    const st = (j.state || "").toUpperCase();
    const badge = row.querySelector(".jf-state");
    badge.textContent = st;
    badge.className = "jf-state " + (st === "R" || st === "RUNNING" ? "st-run" : (st === "PD" || st === "PENDING" ? "st-pend" : "st-other"));
    row.querySelector(".jf-id").textContent = j.id || "";
    row.querySelector(".jf-clock").textContent = j.time || "";
    row.querySelector(".jf-node").textContent = j.node || "";
    function open() {
      if (!j.workdir) return;
      load(j.workdir);
    }
    row.addEventListener("click", open);
    row.addEventListener("keydown", function (ev) {
      if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); open(); }
    });
    frag.appendChild(row);
  });
  list.replaceChildren(frag);
}

async function refreshJobs() {
  if (!jobsHpc || jobsBusy) return;
  const el = $("jobsFloat");
  if (!el || el.classList.contains("hidden")) return;
  jobsBusy = true;
  try {
    const data = await api("/api/jobs");
    lastJobs = data.ok && Array.isArray(data.jobs) ? data.jobs : [];
    renderJobs(lastJobs);
  } catch (err) {
    /* 定时轮询失败不打扰用户 */
  } finally {
    jobsBusy = false;
  }
}

/* ---- 浮窗拖到页面顶端时的吸附放大 ---- */
// 阈值很小：只有顶栏真的贴到页面上沿才触发，普通拖动不受影响。
const TOP_SNAP_Y = 2;        // 触发吸附：顶栏抵达页面上沿
const TOP_SNAP_HYST = 24;    // 离开阈值：避免轻微抖动就退出吸附
// 按视口宽高比分屏：窄屏（≤1.1）向上紧贴即最大化；≤1.5 两屏、≤2.5 三屏、
// ≤3.5 四屏、≤4.5 五屏、>4.5 六屏。四边都不留空隙。
// 横向选区按吸附瞬间窗口中心的落点判断。
function topSnapRect(rect) {
  const vw = window.innerWidth, vh = window.innerHeight;
  const fullW = Math.max(320, vw);
  const fullH = Math.max(200, vh);
  const center = rect.x + rect.w / 2;
  const ratio = vw / Math.max(1, vh);
  const cols = ratio <= 1.1 ? 1 : (ratio <= 1.5 ? 2 : (ratio <= 2.5 ? 3 : (ratio <= 3.5 ? 4 : (ratio <= 4.5 ? 5 : 6))));
  const w = Math.floor(fullW / cols);
  let x = 0;
  if (cols > 1) {
    const col = Math.max(0, Math.min(cols - 1, Math.floor(center / (vw / cols))));
    // 最后一列以页面右缘为准，整除余量不堆在左边。
    x = col === cols - 1 ? vw - w : col * w;
  }
  return { x: Math.round(x), y: 0, w: w, h: fullH };
}
function markTopSnap(el, on) {
  if (!el || !el.dataset) return;
  if (on) el.dataset.topSnap = "1";
  else delete el.dataset.topSnap;
}

// 弹窗最大化：占满整个页面，再点一次回到原始大小
function setModalMaxButton(btn, on) {
  const maxIcon = btn.querySelector(".max-icon");
  const restoreIcon = btn.querySelector(".restore-icon");
  if (maxIcon && restoreIcon) {
    maxIcon.classList.toggle("hidden", on);
    restoreIcon.classList.toggle("hidden", !on);
  } else {
    btn.textContent = on ? tx("还原") : tx("放大");
  }
  const title = on ? tx("缩回原始大小") : tx("放大到整个页面");
  btn.title = title;
  btn.setAttribute("aria-label", title);
}

function resetModalMax(mask) {
  mask.classList.remove("maxed");
  const btn = mask.querySelector(".max-btn");
  if (btn) setModalMaxButton(btn, false);
}

Array.prototype.forEach.call(document.querySelectorAll(".max-btn"), function (btn) {
  btn.onclick = function () {
    const mask = this.closest(".mol-mask");
    const win = mask.querySelector(".mol-win");
    // 最小化态下先还原窗口，再执行最大化
    if (win && win.classList.contains("win-min")) {
      win.classList.remove("win-min");
      minDockRemove(win);
      const saved = mask.dataset.minRect;
      if (saved) { try { const o = JSON.parse(saved); mask._applyFree(o); } catch (e) {} }
      delete mask.dataset.minRect;
      restoreDockTitle(mask);
      layoutMinDock();
    }
    const on = !mask.classList.contains("maxed");
    mask.classList.toggle("maxed", on);
    setModalMaxButton(this, on);
    if (mask.dataset.baseId === "molView" && MC.viewer) {
      requestAnimationFrame(function () { MC.viewer.resize(); MC.viewer.render(); });
    }
  };
});

/* ---- 弹窗浮动：拖动标题栏、右下角调整大小、还原到初始状态 ---- */
function initModalFloating(mask) {
  const MIN_W = 320;
  const MIN_H = 200;
  // 顶端按钮所占宽度：浮窗不得窄于它，否则窄窗时按钮会被压扁、
  // 与文件名/大小/时间挤在同一行。0 表示尚未测量。
  let headMinW = 0;
  function winOf(mask) { return mask.querySelector(".mol-win"); }

  function ensureHandle(mask) {
    const win = winOf(mask);
    if (!win) return;
    ["t", "b", "l", "r", "tl", "tr", "bl", "br"].forEach(function (part) {
      if (!win.querySelector(".mol-rh-" + part)) {
        const h = document.createElement("span");
        h.className = "mol-rh mol-rh-" + part;
        h.setAttribute("aria-hidden", "true");
        h.dataset.corner = part;
        win.appendChild(h);
      }
    });
  }

  function snapshot(mask) {
    // 记录初始位置/尺寸：以未拖动状态下浏览器布局为准
    const win = winOf(mask);
    if (!win) return null;
    if (mask.dataset.initRect) {
      try { return JSON.parse(mask.dataset.initRect); } catch (e) { /* 忽略 */ }
    }
    // 计算 mask 的 flex 居中位置
    const wasFree = win.classList.contains("free");
    const saved = wasFree ? {
      left: win.style.left, top: win.style.top,
      width: win.style.width, height: win.style.height,
      minWidth: win.style.minWidth
    } : null;
    if (wasFree) {
      win.classList.remove("free");
      win.style.left = win.style.top = win.style.width = win.style.height = "";
      win.style.minWidth = "";
    }
    // 入场动画期间 .mol-win 仍带 scale(.96) translateY(8px)，getBoundingClientRect
    // 量到的是缩放后的尺寸（比 CSS 实际小 4%），会让初始大小与「还原」后不一致。
    // 只写内联 transform:none 还不够：.mol-win 带 transition:transform .28s，
    // 新值同样会走过渡，测量瞬间仍是缩放值。必须连 transition 一起关掉。
    // 读写都在同一帧同步完成，浏览器不会渲染中间态，动画也不受影响。
    const prevTransform = win.style.transform;
    const prevTransition = win.style.transition;
    win.style.transition = "none";
    win.style.transform = "none";
    const r = win.getBoundingClientRect();
    win.style.transform = prevTransform;
    win.style.transition = prevTransition;
    const rect = { x: r.left, y: r.top, w: r.width, h: r.height };
    mask.dataset.initRect = JSON.stringify(rect);
    if (wasFree) {
      win.classList.add("free");
      win.style.left = saved.left; win.style.top = saved.top;
      win.style.width = saved.width; win.style.height = saved.height;
      win.style.minWidth = saved.minWidth;
    }
    return rect;
  }

  // exact=true 时不取整：初始定位与「还原」都要落在同一个精确坐标上，
  // 否则 flex 居中的 197.5 会被写成 198，与还原后的位置差半个像素。
  function applyFree(mask, rect, exact) {
    const win = winOf(mask);
    if (!win) return;
    win.classList.add("free");
    if (headMinW) win.style.minWidth = headMinW + "px";
    const r = exact
      ? { x: rect.x, y: rect.y, w: rect.w, h: rect.h }
      : { x: Math.round(rect.x), y: Math.round(rect.y), w: Math.round(rect.w), h: Math.round(rect.h) };
    win.style.left = r.x + "px";
    win.style.top = r.y + "px";
    win.style.width = r.w + "px";
    win.style.height = r.h + "px";
    ensureHandle(mask);
  }

  function resetFree(mask) {
    const win = winOf(mask);
    if (!win) return;
    win.classList.remove("free", "win-min");
    markTopSnap(win, false);
    minDockRemove(win);
    layoutMinDock(); // 浮窗关闭/隐藏后，其余停靠图标自动补位
    restoreDockTitle(mask);
    win.style.left = win.style.top = win.style.width = win.style.height = "";
    win.style.minWidth = "";
    delete mask.dataset.initRect;
    delete mask.dataset.minRect;
    if (mask.dataset.baseId === "molView" && MC.viewer) {
      requestAnimationFrame(function () { try { MC.viewer.resize(); MC.viewer.render(); } catch (e) {} });
    }
  }

  function clampRect(r) {
    r.w = Math.min(Math.max(MIN_W, headMinW, r.w), window.innerWidth);
    r.h = Math.min(Math.max(MIN_H, r.h), window.innerHeight);
    // 约束顶栏边沿的中心点：上边沿中心 (x+w/2, y)、下边沿中心 (x+w/2, y+HEAD) 留在页面内。
    // 与终端浮窗使用同一判断，窗口最多移出半宽，顶栏始终留在屏幕内。
    const HEAD = 44;
    r.x = Math.min(Math.max(-r.w / 2, r.x), window.innerWidth - r.w / 2);
    r.y = Math.min(Math.max(0, r.y), Math.max(0, window.innerHeight - HEAD));
    return r;
  }

  // 首次打开时的位置：
  //  - 没有已有浮窗时，保持浏览器默认的居中布局（不转 free 定位），
  //    这样初始位置与点「还原」后的位置逐像素相同；
  //  - 已有浮窗时，以最近打开的那个为基准，向右下错开一步，形成阶梯排列。
  //    方向固定为右下 —— 之前的候选里含「右上/左上」，浮窗接近占满视口时
  //    右下必然与已有窗口重叠，于是落到了右上，看起来像往上飘。
  // 已有浮窗包括其它 3D/文本/图片窗口、终端浮窗与目录浮窗；最大化窗口无法避让。
  function placeInitial(mask) {
    const win = winOf(mask);
    if (!win || mask.classList.contains("maxed")) return;
    const base = snapshot(mask);
    if (!base) return;
    const gap = 10;
    const vw = window.innerWidth, vh = window.innerHeight;
    // 终端浮窗与目录浮窗是避让对象（不能被新浮窗压住）。
    const avoid = [];
    // 最近打开的浮窗（DOM 顺序即打开顺序）作为错开基准。
    let anchor = null;
    Array.prototype.forEach.call(document.querySelectorAll(".mol-mask:not(.hidden)"), function (m) {
      if (m === mask || m.classList.contains("maxed")) return;
      const w = winOf(m);
      if (!w || w.classList.contains("win-min")) return;
      const r = w.getBoundingClientRect();
      anchor = { x: r.left, y: r.top };
    });
    Array.prototype.forEach.call(document.querySelectorAll(".term-wrap.floating, #browser.floating"), function (w) {
      if (w.classList.contains("win-min")) return;
      const r = w.getBoundingClientRect();
      if (r.width > 1 && r.height > 1) avoid.push(r);
    });
    function hits(r) {
      return avoid.some(function (o) {
        return r.x < o.right + gap && r.x + r.w > o.left - gap &&
               r.y < o.bottom + gap && r.y + r.h > o.top - gap;
      });
    }
    // 没有任何已有浮窗：保持默认居中布局，初始位置与「还原」后一致。
    if (!anchor) {
      mask.dataset.homeDocked = "1";
      delete mask.dataset.initRect;
      return;
    }
    mask.dataset.homeDocked = "0";
    const maxX = Math.max(0, vw - base.w), maxY = Math.max(0, vh - base.h);
    // 错开步长：水平固定 28px，垂直取可用空间（不足时为 0，只做水平错开）。
    const OFF = 28;
    const roomDown = Math.max(0, maxY - anchor.y);
    const offY = Math.max(0, Math.min(OFF, roomDown));
    const offX = OFF;
    let best = null;
    // 沿右下方向逐级推进：优先第一个不压住终端/目录浮窗的位置；
    // 全都被压住时用第一级（此时与已有浮窗重叠不可避免，靠层级区分）。
    for (let n = 1; n <= 12; n++) {
      const r = { x: Math.max(0, Math.min(maxX, anchor.x + n * offX)),
                  y: Math.max(0, Math.min(maxY, anchor.y + n * offY)),
                  w: base.w, h: base.h };
      if (!best) best = r;
      if (!hits(r)) { best = r; break; }
    }
    // 记录初始位置，供「还原」回到同一处。
    mask.dataset.initRect = JSON.stringify({ x: best.x, y: best.y, w: best.w, h: best.h });
    applyFree(mask, best, true);
  }
  mask._placeInitial = function () { placeInitial(mask); };

  // 归位到「首次打开时的位置」，与初始状态完全一致：
  //  - 首个浮窗初始保持浏览器默认的居中布局（不转 free），「还原」同样回到居中；
  //  - 后续浮窗初始已向右下错开，「还原」同样回到那个错开位置。
  function restoreHome(mask) {
    const win = winOf(mask);
    if (!win) return;
    if (mask.dataset.homeDocked === "1") { resetFree(mask); return; }
    let rect = null;
    if (mask.dataset.initRect) {
      try { rect = JSON.parse(mask.dataset.initRect); } catch (e) { rect = null; }
    }
    if (!rect) { resetFree(mask); return; }
    win.classList.remove("win-min");
    markTopSnap(win, false);
    minDockRemove(win);
    layoutMinDock();
    restoreDockTitle(mask);
    applyFree(mask, rect, true);
  }

  mask._snapshot = function () { return snapshot(mask); };
  mask._applyFree = function (rect, exact) { applyFree(mask, rect, exact); };
  mask._resetFree = function () { resetFree(mask); };
  mask._restoreHome = function () { restoreHome(mask); };
  // 页面尺寸变化时，对已自由定位且非最小化的浮窗重新 clamp，保证顶栏中心点仍在页面内。
  mask._reclamp = function () {
    const win = winOf(mask);
    if (!win || !win.classList.contains("free") || win.classList.contains("win-min")) return;
    if (mask.classList.contains("maxed")) return;
    applyFree(mask, clampRect(snapshot(mask)));
  };

  const head = mask.querySelector(".mol-head");
  const win = winOf(mask);
  if (!head || !win) return;
  ensureHandle(mask);

  // 浮窗顶端右键：最小化 / 最大化 / 还原 / 脱离 / 返回。
  head.addEventListener("contextmenu", function (e) {
    e.preventDefault();
    e.stopPropagation();
    showWinTopMenu(head, e.clientX, e.clientY);
  });

  // 顶端按钮整组所占宽度：浮窗最窄只能到按钮宽度。
  // 文件名/大小/时间与顶端按钮始终排在同一行，宽度不够时由文件名部分用省略号截断，
  // 按钮组不被压缩、不折行。
  const headBtns = head.querySelector(".mol-head-btns");
  function syncHeadMinWidth() {
    if (!headBtns || win.classList.contains("win-min")) return;
    const cs = getComputedStyle(win);
    const padX = (parseFloat(cs.paddingLeft) || 0) + (parseFloat(cs.paddingRight) || 0);
    const bw = Math.ceil(headBtns.getBoundingClientRect().width);
    if (!bw) return;
    headMinW = Math.ceil(bw + padX + 2);
    if (win.classList.contains("free")) win.style.minWidth = headMinW + "px";
  }
  syncHeadMinWidth();
  if (headBtns && window.ResizeObserver) {
    // 存档、下载等按钮显示或隐藏会改变按钮组宽度，跟着更新最小宽度。
    const ro = new ResizeObserver(function () { syncHeadMinWidth(); });
    ro.observe(headBtns);
  }

    // 拖动标题栏
    let drag = null;
    head.addEventListener("pointerdown", function (e) {
      if (e.button !== 0) return;
      if (mask.classList.contains("maxed") || win.classList.contains("win-min")) return;
      if (e.target.closest("button")) return;
      const rect = win.classList.contains("free")
        ? { x: parseFloat(win.style.left) || 0, y: parseFloat(win.style.top) || 0,
            w: win.getBoundingClientRect().width, h: win.getBoundingClientRect().height }
        : snapshot(mask);
      if (!rect) return;
      drag = { dx: e.clientX - rect.x, dy: e.clientY - rect.y, w: rect.w, h: rect.h, id: e.pointerId };
      // 精确写入：docked 浮窗的居中坐标可能是 .5，取整会让窗口在按下瞬间跳半个像素。
      applyFree(mask, rect, true);
      try { head.setPointerCapture(e.pointerId); } catch (err) {}
      e.preventDefault();
    });
    head.addEventListener("pointermove", function (e) {
      if (!drag) return;
      e.preventDefault();
      const raw = { x: e.clientX - drag.dx, y: e.clientY - drag.dy, w: drag.w, h: drag.h };
      const r = clampRect(raw);
      if (raw.y <= (drag.snap ? TOP_SNAP_HYST : TOP_SNAP_Y)) {
        if (!drag.snap) drag.prev = { w: r.w, h: r.h };
        drag.snap = true;
        const snapped = topSnapRect(r);
        drag.w = snapped.w;
        drag.h = snapped.h;
        applyFree(mask, snapped);
        markTopSnap(win, true);
      } else {
        if (drag.snap && drag.prev) { drag.w = drag.prev.w; drag.h = drag.prev.h; }
        drag.snap = false;
        markTopSnap(win, false);
        applyFree(mask, clampRect({ x: e.clientX - drag.dx, y: raw.y, w: drag.w, h: drag.h }));
      }
    });
    const endDrag = function () {
      if (!drag) return;
      try { head.releasePointerCapture(drag.id); } catch (err) {}
      drag = null;
    };
    head.addEventListener("pointerup", endDrag);
    head.addEventListener("pointercancel", endDrag);

    // 四边/四角 resize
    let resize = null;
    win.querySelectorAll(".mol-rh").forEach(function (handle) {
      handle.addEventListener("pointerdown", function (e) {
        if (mask.classList.contains("maxed") || win.classList.contains("win-min")) return;
        e.stopPropagation();
        markTopSnap(win, false);
        const r = win.getBoundingClientRect();
        resize = {
          startX: e.clientX, startY: e.clientY,
          x: r.left, y: r.top, w: r.width, h: r.height,
          corner: handle.dataset.corner, id: e.pointerId
        };
        applyFree(mask, { x: r.left, y: r.top, w: r.width, h: r.height });
        try { handle.setPointerCapture(e.pointerId); } catch (err) {}
        e.preventDefault();
      });
      handle.addEventListener("pointermove", function (e) {
        if (!resize) return;
        e.preventDefault();
        const dx = e.clientX - resize.startX;
        const dy = e.clientY - resize.startY;
        let x = resize.x, y = resize.y, w = resize.w, h = resize.h;
        const c = resize.corner;
        if (c === "br" || c === "tr" || c === "r") w = resize.w + dx;
        else if (c === "bl" || c === "tl" || c === "l") { w = Math.max(MIN_W, resize.w - dx); x = resize.x + (resize.w - w); }
        if (c === "br" || c === "bl" || c === "b") h = resize.h + dy;
        else if (c === "tr" || c === "tl" || c === "t") { h = Math.max(MIN_H, resize.h - dy); y = resize.y + (resize.h - h); }
        applyFree(mask, clampRect({ x: x, y: y, w: w, h: h }));
      });
      const endResize = function () {
        if (!resize) return;
        try { handle.releasePointerCapture(resize.id); } catch (err) {}
        resize = null;
        if (mask.dataset.baseId === "molView" && MC.viewer) {
          requestAnimationFrame(function () { try { MC.viewer.resize(); MC.viewer.render(); } catch (e) {} });
        }
      };
      handle.addEventListener("pointerup", endResize);
      handle.addEventListener("pointercancel", endResize);
    });

    // 最小化态点击顶栏标题文字还原（跳过按钮）
    head.addEventListener("click", function (e) {
      const win0 = winOf(mask);
      if (!win0 || !win0.classList.contains("win-min")) return;
      if (e.target.closest("button")) return;
      if (e.target.closest("h2")) { e.stopPropagation(); restoreBtn.click(); }
    });

    // 双击顶栏：最大化 / 再次双击还原（跳过按钮；最小化态交给单击还原）。
    // 复用 .max-btn 的点击逻辑，保持与按钮一致的几何记忆与 resize 处理。
    head.addEventListener("dblclick", function (e) {
      if (e.target.closest("button")) return;
      const win0 = winOf(mask);
      if (!win0 || win0.classList.contains("win-min")) return;
      const maxBtn = mask.querySelector(".max-btn");
      if (!maxBtn) return;
      e.preventDefault();
      e.stopPropagation();
      maxBtn.click();
    });

    // 最小化：主体隐藏、只留顶栏，停靠页面下方
    const minBtn = mask.querySelector(".min-btn");
    if (minBtn) {
      minBtn.addEventListener("click", function (e) {
        e.stopPropagation();
        const win = winOf(mask);
        if (!win || win.classList.contains("win-min")) return;
        // 记录当前几何，供还原恢复；最大化态先退回之前的尺寸。
        let r;
        if (mask.classList.contains("maxed")) {
          resetModalMax(mask);
          const saved = mask.dataset.minRect;
          if (saved) {
            try { const o = JSON.parse(saved); applyFree(mask, o, true); } catch (err) {}
          }
        }
        r = win.getBoundingClientRect();
        mask.dataset.minRect = JSON.stringify({ x: r.left, y: r.top, w: r.width, h: r.height });
        // 停靠栏只显示文件名：保存完整标题，再精简为纯文件名
        const h2 = head.querySelector("h2");
        if (h2) {
          if (mask.dataset.fullTitle === undefined) mask.dataset.fullTitle = h2.textContent;
          const name = dockFileName(mask, h2);
          const tag = String(mask.dataset.dockTag || "");
          h2.dataset.dockName = tag ? name + " · " + tag : name;
          h2.textContent = name;
        }
        win.classList.add("win-min");
        minDockAdd(win);
        bringFloatToFront(mask);
        layoutMinDock();
        if (mask.dataset.baseId === "molView" && MC.viewer) {
          requestAnimationFrame(function () { try { MC.viewer.resize(); MC.viewer.render(); } catch (e) {} });
        }
      });
    }

    // 还原：最小化时回到最小化前位置/尺寸；否则归位弹窗
    const restoreBtn = mask.querySelector(".restore-btn");
    if (restoreBtn) {
      restoreBtn.addEventListener("click", function (e) {
        e.stopPropagation();
        const win = winOf(mask);
        if (win && win.classList.contains("win-min")) {
          win.classList.remove("win-min");
          minDockRemove(win);
          const saved = mask.dataset.minRect;
          if (saved) {
            try { const o = JSON.parse(saved); applyFree(mask, o, true); } catch (err) {}
          }
          delete mask.dataset.minRect;
          const h2 = head.querySelector("h2");
          if (h2 && mask.dataset.fullTitle !== undefined) {
            h2.textContent = mask.dataset.fullTitle;
            delete mask.dataset.fullTitle;
          }
          if (h2) delete h2.dataset.dockName;
          bringFloatToFront(mask);
          layoutMinDock();
        } else {
          resetModalMax(mask);
          if (typeof mask._restoreHome === "function") mask._restoreHome();
          else resetFree(mask);
        }
        if (mask.dataset.baseId === "molView" && MC.viewer) {
          requestAnimationFrame(function () { try { MC.viewer.resize(); MC.viewer.render(); } catch (e) {} });
        }
      });
    }
}

// 弹窗每次隐藏时清除 free 状态，回到初始居中
const modalObserver = new MutationObserver(function (muts) {
  muts.forEach(function (m) {
    const mask = m.target;
    if (!(mask instanceof HTMLElement)) return;
    if (mask.classList.contains("hidden") && typeof mask._resetFree === "function") mask._resetFree();
  });
});
function observeModal(mask) {
  modalObserver.observe(mask, { attributes: true, attributeFilter: ["class"] });
}
["molView", "quickView"].forEach(function (id) {
  const mask = document.getElementById(id);
  if (mask) { initModalFloating(mask); observeModal(mask); }
});

/* 空白点击不关闭弹窗（按需求移除），仅 ESC 或关闭按钮退出 */
$("btnQuickClose").onclick = closeQuickWithConfirm;
$("btnNewText").onclick = openNewText;
$("btnNewDir").onclick = openNewDir;
$("btnDownloadSel").onclick = downloadSelected;
initBrowserFloat();
initBrowserDrop();
syncDownloadButton();
document.addEventListener("click", closeMenu);
document.addEventListener("click", function (ev) {
  if (MC.longPressClickGuard) { MC.longPressClickGuard = false; return; }
  const periodic = $("molPeriodicPanel");
  if (periodic && !periodic.classList.contains("hidden")) {
    if (ev.target && periodic.contains(ev.target)) return;
    molHidePeriodicPanel();
    const add = $("molAddPanel");
    if (add && !add.classList.contains("hidden") && ev.target && add.contains(ev.target)) return;
  }
  const panel = $("molPickPanel");
  if (!panel || panel.classList.contains("hidden")) {
    molClosePickPops();
    const add = $("molAddPanel");
    if (add && !add.classList.contains("hidden") && ev.target && !add.contains(ev.target)) molHideAddPanel();
    return;
  }
  if (panel.contains(ev.target)) {
    if (!ev.target.closest(".mol-pick-pop") && !ev.target.closest(".mol-pick-num-btn")) molClosePickPops();
    return;
  }
  molClosePickPops();
  const win = panel.closest(".mol-win");
  if (win && win.contains(ev.target)) molHidePickPanel();
});
document.addEventListener("keydown", function (event) {
  if (event.key !== "Escape") return;
  if (!$("molSaveBox").classList.contains("hidden")) { closeMolSave(); return; }
  if (!$("fileMenu").classList.contains("hidden")) { closeMenu(); return; }
  const periodic = $("molPeriodicPanel");
  if (periodic && !periodic.classList.contains("hidden")) { molHidePeriodicPanel(); return; }
  const addPanel = $("molAddPanel");
  if (addPanel && !addPanel.classList.contains("hidden")) { molHideAddPanel(); return; }
  const pickPanel = $("molPickPanel");
  if (pickPanel && !pickPanel.classList.contains("hidden")) { molHidePickPanel(); return; }
  if (MC.atomPanel && MC.atomPanel.panel) { molHideAtomPanel(); return; }
  const openMask = activeMask && !activeMask.classList.contains("hidden")
    ? activeMask : document.querySelector(".mol-mask:not(.hidden)");
  if (openMask && openMask.dataset.baseId === "quickView") { closeQuickWithConfirm(); return; }
  if (openMask && openMask.dataset.baseId === "molView") closeStructureWithConfirm();
});
window.addEventListener("resize", function () {
  molClampGizmo();
  molLayoutColorSwatches();
  if (!MC.viewer) return;
  MC.viewer.resize();
  MC.viewer.render();
});
// 页面尺寸变化后，重新约束所有文件浮窗，使顶栏边沿中心点仍在页面内。
window.addEventListener("resize", function () {
  Array.prototype.forEach.call(document.querySelectorAll(".mol-mask"), function (m) {
    if (m._reclamp) m._reclamp();
  });
});

(function () {
  const letters = Array.prototype.slice.call(document.querySelectorAll(".wordmark span"));
  function rand(min, max) { return Math.random() * (max - min) + min; }
  function pop(el) {
    const rot = (Math.random() < 0.5 ? -1 : 1) * rand(12, 30);
    const scale = rand(0.72, 1.45);
    const skew = rand(-12, 12);
    const dx = rand(-4, 4);
    const dy = rand(-4, 4);
    el.style.transition = "transform .3s cubic-bezier(.34, 1.56, .64, 1)";
    el.style.transform = "translate(" + dx.toFixed(1) + "px, " + dy.toFixed(1) + "px) rotate(" + rot.toFixed(1) + "deg) scale(" + scale.toFixed(2) + ") skew(" + skew.toFixed(1) + "deg)";
    clearTimeout(el._timer);
    el._timer = setTimeout(function () {
      el.style.transition = "transform .5s cubic-bezier(.34, 1.56, .64, 1)";
      el.style.transform = "";
    }, 420);
  }
  letters.forEach(function (el) {
    el.addEventListener("mouseenter", function () { pop(el); });
    el.addEventListener("click", function () { pop(el); });
  });
})();

async function runInit() {
  try {
    const info = await api("/api/info");
    applyInfo(info);
    const params = new URLSearchParams(location.search);
    const detachKind = params.get("detach") || "";
    const detachPath = params.get("path") || "";
    document.body.className = document.body.className
      .replace(/\bdetach-(structure|file|terminal|browser)\b/g, "").trim();
    if (["structure", "file", "terminal", "browser"].indexOf(detachKind) >= 0) {
      document.body.classList.add("detach-" + detachKind);
      const titles = { structure: "结构", file: "文件", terminal: "终端", browser: "目录" };
      document.title = (titles[detachKind] || "") + " · McTa";
    }
    if (detachKind !== "structure" && detachKind !== "file") {
      await load((detachKind === "browser" && detachPath) ? detachPath : "");
      startTerminal();
      state.watchTimer = setInterval(watchDir, 2000);
    }
    if (detachKind === "structure" && detachPath && typeof openStructure === "function") {
      await openStructure(detachPath);
    } else if (detachKind === "file" && detachPath) {
      await openFile(detachPath, false);
    } else if (detachKind === "terminal") {
      const tb = document.querySelector('button[data-term-act="max"]');
      if (tb) tb.click();
    } else if (detachKind === "browser") {
      const bb = document.querySelector('button[data-browser-act="max"]');
      if (bb) bb.click();
    }
  } catch (err) {
    toast(err.message, true);
  }
}

// 关键：app.js 与 viewer.js 是两个同步脚本，app.js 在前。init 若在 app.js 执行时
// 立即启动，其 await 续体可能在 viewer.js 尚未加载时就调用定义在 viewer.js 的函数
// （syncCwd/termSize 等），导致偶发 "xxx is not defined" 并中断整个初始化 → 连接不上。
// DOMContentLoaded 时两个同步脚本都已执行完，所有函数就绪，再启动即可根除该竞态。
function startInitWhenReady() {
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", runInit, { once: true });
  } else {
    runInit();
  }
}
startInitWhenReady();

/* ---------- MIT License：打字机浮层 ---------- */
(function initLicense() {
  const LICENSE_LINES = [
    "MIT License",
    "",
    "Copyright (c) 2026 Kan",
    "",
    "Permission is hereby granted, free of charge, to any person obtaining a copy",
    "of this software and associated documentation files (the \"Software\"), to deal",
    "in the Software without restriction, including without limitation the rights",
    "to use, copy, modify, merge, publish, distribute, sublicense, and/or sell",
    "copies of the Software, and to permit persons to whom the Software is",
    "furnished to do so, subject to the following conditions:",
    "",
    "The above copyright notice and this permission notice shall be included in all",
    "copies or substantial portions of the Software.",
    "",
    "THE SOFTWARE IS PROVIDED \"AS IS\", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR",
    "IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,",
    "FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE",
    "AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER",
    "LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,",
    "OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE",
    "SOFTWARE."
  ];
  const LICENSE_TEXT = LICENSE_LINES.join("\n");
  const overlay = $("licenseOverlay");
  const out = $("licenseText");
  if (!overlay || !out) return;
  let timer = null;

  function hide() {
    if (timer) { clearInterval(timer); timer = null; }
    overlay.classList.add("hidden");
  }
  function show(ev) {
    if (ev) { ev.preventDefault(); ev.stopPropagation(); }
    if (timer) { clearInterval(timer); timer = null; }
    // 先把全部行放进 DOM 并隐藏，首行从一开始就在全文显示时的最终位置。
    out.textContent = "";
    const frag = document.createDocumentFragment();
    LICENSE_LINES.forEach(function (line) {
      const span = document.createElement("span");
      span.className = "license-line";
      span.textContent = line;
      frag.appendChild(span);
    });
    out.appendChild(frag);
    const rows = out.querySelectorAll(".license-line");
    out.scrollTop = 0;
    overlay.classList.remove("hidden");
    let i = 0;
    function reveal() {
      if (i >= rows.length) { clearInterval(timer); timer = null; return; }
      const row = rows[i];
      row.classList.add("shown");
      // 仅当屏幕放不下时，才向上移动到刚显示的行。
      const bottom = row.offsetTop + row.offsetHeight;
      if (bottom > out.scrollTop + out.clientHeight) out.scrollTop = bottom - out.clientHeight;
      else if (row.offsetTop < out.scrollTop) out.scrollTop = row.offsetTop;
      i += 1;
    }
    reveal();
    if (i < rows.length) timer = setInterval(reveal, 80);
  }
  ["sideMit", "footMit"].forEach(function (id) {
    const el = $(id);
    if (!el) return;
    el.addEventListener("click", show);
    el.addEventListener("keydown", function (e) {
      if (e.key === "Enter" || e.key === " ") show(e);
    });
  });
  overlay.addEventListener("click", hide);
  document.addEventListener("click", function (ev) {
    if (overlay.classList.contains("hidden")) return;
    if (ev.target.closest && ev.target.closest(".license-link")) return;
    hide();
  });
  document.addEventListener("keydown", function (ev) {
    if (ev.key === "Escape" && !overlay.classList.contains("hidden")) hide();
  });
})();

