function hasWebGL() {
  try {
    const canvas = document.createElement("canvas");
    return !!(window.WebGLRenderingContext &&
      (canvas.getContext("webgl") || canvas.getContext("experimental-webgl")));
  } catch (err) {
    return false;
  }
}

function molLabel() {
  $("molCount").textContent = (MC.index + 1) + " / " + MC.frames;
  $("molRange").value = String(MC.index);
}

function showMolFrame(index) {
  if (!MC.viewer || MC.frames < 1) return;
  MC.index = ((index % MC.frames) + MC.frames) % MC.frames;
  MC.viewer.setFrame(MC.index);
  // 换帧后 3Dmol 使用新一帧的原子对象，自动键级/单键覆盖/全局键级都需重新写入。
  MC.bondBaseOrders = {};
  molApplyBondStyles();
  // 播放中跳过逐帧重建命中几何（会卡顿）；暂停后由 stopMolPlay 补注册。
  // 单步/拖动切帧时 MC.timer 已清空，这里立即给当前帧注册拾取。
  if (!MC.timer) {
    molEnableFrameClickables();
    molRebuildBondPickShapes();
    molRedrawSupercell();
  }
  MC.viewer.render();
  // 轨迹播放：保留选中的原子，并按当前帧重新取坐标后重画测量，
  // 这样距离/角度会随帧实时变化；没有选中时无需重画。
  if ((MC.pickAtoms || []).length || (MC.pickBonds || []).length) molRefreshPicksForFrame();
  if (MC.selectMode && (MC.selectedAtoms || []).length) { molRedrawSelection(); molFillAtomPanel(); }
  else if (Object.keys(MC.atomDeleted || {}).length || Object.keys(MC.atomEdits || {}).length) {
    molApplyAtomEdits();
    molApplyHiddenAtoms();
    if (Object.keys(MC.atomEdits || {}).length) MC.viewer.addStyle({}, {});
    if (MC.viewer.render) MC.viewer.render();
  }
  molDrawFixedLabels();
  molLabel();
  molMarkViewDirty();
}

// 多帧轨迹切帧后重新给“当前帧”的原子注册点击回调。
// 3Dmol 的 setFrame 会把 model.atoms 换成对应帧的原子对象，而 setClickable
// 只给调用时的 this.atoms 打 clickable / intersectionShape 标记；不重新注册
// 的话新帧原子射线命中不到，就只能在第一帧选中原子测距/测角。
function molEnableFrameClickables() {
  if (!MC.viewer || !MC.viewer.setClickable || MC.frames < 1) return;
  try { MC.viewer.setClickable({}, true, molOnAtomClick); }
  catch (err) { /* 注册失败不影响切帧，仅该帧无法拾取 */ }
}

// 轨迹切帧后刷新测量：用保存的 model/index 从当前帧重新取原子对象
// （3Dmol 的 setFrame 会把该帧坐标写入 model.atoms，selectedAtoms 返回的就是更新后的引用），
// 再据此重算元素名、连线与距离/角度。取不到时退化为原对象，保持选中不丢。
function molRefreshPicksForFrame() {
  if (!MC.viewer || (!(MC.pickAtoms || []).length && !(MC.pickBonds || []).length)) return;
  MC.pickAtoms = MC.pickAtoms.map(function (atom) {
    let cur = atom;
    try {
      if (MC.viewer.selectedAtoms && Number.isInteger(atom.index)) {
        const sel = { index: atom.index };
        if (atom.model !== undefined) sel.model = atom.model;
        const hits = MC.viewer.selectedAtoms(sel);
        if (hits && hits.length) cur = hits[0];
      }
    } catch (err) { /* 取帧失败时沿用原原子 */ }
    return cur;
  });
  molDrawMeasure();
}

// 播放方向：+1 正放、-1 倒放；0 表示未播放。
// 播放时对应按钮变暂停图标，另一个按钮恢复各自的三角形。
function setMolPlayIcon(playing, dir) {
  const fwd = document.getElementById("molPlayIcon");
  const back = document.getElementById("molPlayBackIcon");
  const pause = '<rect x="6" y="5" width="4" height="14"/><rect x="14" y="5" width="4" height="14"/>';
  const fwdTri = '<path d="M7 5l12 7-12 7z"/>';
  const backTri = '<path d="M17 5 5 12l12 7z"/>';
  if (fwd) fwd.innerHTML = (playing && dir === 1) ? pause : fwdTri;
  if (back) back.innerHTML = (playing && dir === -1) ? pause : backTri;
  if ($("molPlay")) $("molPlay").title = tx((playing && dir === 1) ? "暂停" : "播放");
  if ($("molPlayBack")) $("molPlayBack").title = tx((playing && dir === -1) ? "暂停" : "倒放");
}

function stopMolPlay() {
  if (MC.timer) { clearInterval(MC.timer); MC.timer = null; }
  MC.playDir = 0;
  setMolPlayIcon(false, 0);
  // 暂停在任意帧后，当前帧原子与键需要重新注册才能被右键拾取。
  molEnableFrameClickables();
  molRebuildBondPickShapes();
  molRedrawSupercell();
}

function startMolPlay(dir) {
  if (!MC.viewer || MC.frames < 2) return;
  const step = dir === -1 ? -1 : 1;
  stopMolPlay();
  MC.playDir = step;
  setMolPlayIcon(true, step);
  const speed = Number(getMolSpeed()) || 1;
  const interval = Math.max(40, Math.round(MOL_BASE_MS / speed));
  MC.timer = setInterval(function () {
    if (!MC.viewer) { stopMolPlay(); return; }
    showMolFrame(MC.index + step);
  }, interval);
}

// 晶胞棱与测量连线改由浏览器 2D canvas 覆盖层绘制：GL 线固定 1px、圆柱又经过
// WebGL 抗锯齿，缩放后容易发虚。线宽滑杆直接映射到 CSS 像素，不随投影方向变化；
// 线型由 cell.style 控制（无/实线/虚线），visible=false 时不画线；靠前的原子与键会按投影深度遮住这些线。
// repeat=[na,nb,nc] 为沿 A/B/C 的扩胞数；所有格线都画出，保留晶胞之间的分隔线。
// 以下样式只保存在页面状态中，可在空白处右键的“样式设置”弹窗中调整，即时生效。
// 坐标轴 x/y/z（左上角指示器）、晶格 o/a/b/c 与测量标注共用同一默认字号。
// 三者都走浏览器原生文本栅格化：x/y/z 是 2D canvas，另两者是 DOM 覆盖层。
// 默认均为 400 字重；只有选用 Bold 字体（如 Times New Roman Bold）时才用 700。
const MOL_LABEL_FONT_DEFAULT = 14;
let molCellStyle = { radius: 0.001, dashed: true, visible: true, repeat: [1, 1, 1],
                     dashPattern: "standard", color: "#0000FF", labels: true,
                     fontSize: MOL_LABEL_FONT_DEFAULT,
                     wrapMode: "as-is" };  // as-is 按文件坐标；inside 把原子折回晶胞内部
const MOL_CELL_REPEAT_MAX = 12;
// 晶格与测量共用的虚线样式：长度单位为 Å，按当前视图比例换算成屏幕上的线型。
// 点划线用四段循环（画、空、点、空），其余用两段循环。
const MOL_CELL_DASH_PATTERNS = [
  { key: "short", label: "短虚线", pattern: [0.08, 0.06] },
  { key: "standard", label: "标准虚线", pattern: [0.35, 0.15] },
  { key: "long", label: "长虚线", pattern: [0.60, 0.20] },
  { key: "dot", label: "点线", pattern: [0.02, 0.06] },
  { key: "dashdot", label: "点划线", pattern: [0.30, 0.08, 0.02, 0.08] }
];
function molCellDashPattern(key) {
  const hit = MOL_CELL_DASH_PATTERNS.find(function (p) { return p.key === key; });
  return hit ? hit.pattern : MOL_CELL_DASH_PATTERNS[0].pattern;
}
function molMeasureDashPattern(key) {
  const hit = MOL_CELL_DASH_PATTERNS.find(function (p) { return p.key === key; });
  if (hit) return hit.pattern;
  const fallback = MOL_CELL_DASH_PATTERNS.find(function (p) { return p.key === "dashdot"; });
  return fallback ? fallback.pattern : MOL_CELL_DASH_PATTERNS[1].pattern;
}
// 线宽滑杆只决定屏幕上的显示粗细，不随投影方向/长度变化。
// 0.001 → 1px，0.05 → 5px；不足 1px 的线仍按 1px 绘制，避免发虚。
function molLineStrokeWidth(radius) {
  const r = Number(radius);
  if (!(r > 0)) return 1;
  return Math.max(1, Math.min(5, r * 100));
}
// 旧存档里若只有段长/间隙数值，映射到最接近的预设样式。
function molNearestCellDashPattern(dash, gap) {
  const d = Number(dash) || 0.35, g = Number(gap) || 0.15;
  let best = MOL_CELL_DASH_PATTERNS[1], score = Infinity;
  MOL_CELL_DASH_PATTERNS.forEach(function (p) {
    const s = Math.abs(p.pattern[0] - d) + Math.abs((p.pattern[1] || 0.15) - g);
    if (s < score) { score = s; best = p; }
  });
  return best.key;
}
let molAxisVisible = true;  // 左上角坐标轴指示器是否显示（样式设置 → 外观 → 显示坐标轴）
let molDepthCue = 0;  // 0 = 关闭深度雾，1 = 最强
// 轴箭头默认值：半径 0.06、不透明、红/绿/蓝三色（箭头位置不再单独设置，固定在轴末端）。
// length 为轴长倍率：默认 0.3；改小缩短、改大延长，即时生效。
// 轴标签与测量标注共用同一套字体选择；选项名一律用英文字体名，中文界面也不翻译。
// 3Dmol 把 font 拼到字号之后（"<px>px  <font>"），CSS font 简写不接受字号之后的
// italic/bold，故带字形样式的选项统一用 @font-face 别名传递，而不是 "italic " 前缀。
// 旧存档中的 "italic …" 仍迁移到 serif italic 别名。
const MOL_FONT_FAMILIES = [
  { key: "Sans",    label: "sans-serif", value: "sans-serif" },
  { key: "Serif",   label: "serif",      value: "Georgia, 'Times New Roman', serif" },
  { key: "Mono",    label: "Monospace",  value: "ui-monospace, Consolas, 'Courier New', monospace" },
  { key: "Rounded", label: "Rounded",    value: "'Trebuchet MS', 'Segoe UI', sans-serif" }
];
const MOL_ITALIC_SERIF_FAMILY = '"MctaSerifItalic", Georgia, "Times New Roman", serif';
const MOL_LABEL_FONTS = [
  MOL_FONT_FAMILIES[1], // serif
  { key: "SerifItalic",     label: "serif italic",             value: MOL_ITALIC_SERIF_FAMILY },
  MOL_FONT_FAMILIES[0], // sans-serif
  { key: "UISans",          label: "ui-sans-serif",            value: "ui-sans-serif, system-ui, sans-serif" },
  MOL_FONT_FAMILIES[2], // Monospace
  MOL_FONT_FAMILIES[3], // Rounded
  { key: "Times",           label: "Times New Roman",          value: '"Times New Roman", serif' },
  { key: "TimesItalic",     label: "Times New Roman Italic",   value: '"MctaTimesItalic", "Times New Roman", serif' },
  { key: "TimesBold",       label: "Times New Roman Bold",     value: '"MctaTimesBold", "Times New Roman", serif' },
  { key: "TimesBoldItalic",  label: "Times New Roman Bold Italic", value: '"MctaTimesBoldItalic", "Times New Roman", serif' }
];
function molFontValue(key) {
  const hit = MOL_LABEL_FONTS.filter(function (f) { return f.key === key; })[0];
  return hit ? hit.value : MOL_FONT_FAMILIES[0].value;
}
// 坐标轴标签默认 Times New Roman 斜体；测量标注默认 Times New Roman。
const MOL_AXIS_FONT_DEFAULT = molFontValue("TimesItalic");
const MOL_MEASURE_FONT_DEFAULT = molFontValue("Times");
// 晶胞原点 o 与三个晶格方向 a/b/c 的标注。沿用 Times New Roman Italic 的
// @font-face 别名传递斜体；颜色 o 黑 / a 红 / b 绿 / c 蓝。
const MOL_CELL_LABEL_FONT = molFontValue("TimesItalic");

// 3D 标签改为 DOM 覆盖层：文字由浏览器直接栅格化，和左上角 x/y/z 使用同一套
// CSS font 简写（字重随字体选择，普通 400 / Bold 700），不再经过 WebGL 纹理采样。
// 位置仍由 3Dmol 的 modelToScreen 投影得到，只是把文档坐标换算成画布内坐标。
function molEnsureLabelOverlay(host) {
  if (!host) return null;
  let overlay = host.querySelector(".mol-label-overlay");
  if (overlay) return overlay;
  overlay = document.createElement("div");
  overlay.className = "mol-label-overlay";
  overlay.style.position = "absolute";
  overlay.style.left = "0";
  overlay.style.top = "0";
  overlay.style.right = "0";
  overlay.style.bottom = "0";
  overlay.style.zIndex = "2";
  overlay.style.overflow = "hidden";
  overlay.style.pointerEvents = "none";
  host.appendChild(overlay);
  return overlay;
}

function molRemoveLabel(label) {
  if (!label || !label.el) return;
  if (label.el.parentNode) label.el.parentNode.removeChild(label.el);
}

function molClearLabels(labels) {
  (labels || []).forEach(molRemoveLabel);
  if (labels) labels.length = 0;
}

function molLabelFontCss(spec) {
  const size = Math.max(1, parseInt(spec.fontSize, 10) || MOL_LABEL_FONT_DEFAULT);
  const family = spec.font || MOL_FONT_FAMILIES[0].value;
  return molCanvasFont(molFontWeight(family, spec.bold), size, family);
}

function molPositionLabel(label, host, viewer) {
  if (!label || !label.el) return;
  const v = viewer || (typeof MC !== "undefined" && MC.viewer);
  const h = host || $("molCanvas");
  if (!v || !h || typeof v.modelToScreen !== "function") {
    label.el.style.display = "none";
    return;
  }
  let p = null;
  try { p = v.modelToScreen(label.pos); } catch (err) { /* 投影失败则隐藏 */ }
  if (!p || !isFinite(p.x) || !isFinite(p.y)) {
    label.el.style.display = "none";
    return;
  }
  const off = molFitCanvasOffset(v, h);
  const x = p.x - off.x;
  const y = p.y - off.y;
  const W = h.clientWidth || 0;
  const H = h.clientHeight || 0;
  const margin = 64;  // 允许标签部分越出画布，完全离开后才隐藏
  if (W && H && (x < -margin || y < -margin || x > W + margin || y > H + margin)) {
    label.el.style.display = "none";
    return;
  }
  label.el.style.display = "block";
  label.el.style.left = x.toFixed(1) + "px";
  label.el.style.top = y.toFixed(1) + "px";
}

function molUpdateLabelOverlay() {
  const v = (typeof MC !== "undefined") && MC.viewer;
  const host = $("molCanvas");
  if (!v || !host) return;
  (MC.cellLabels || []).concat(MC.measureLabels || [], MC.fixedLabels || []).forEach(function (label) {
    molPositionLabel(label, host, v);
  });
}

// 晶格棱与测量连线改由浏览器 2D canvas 覆盖层绘制：3Dmol 的 GL 线固定 1px，
// 圆柱又经过 WebGL 抗锯齿/着色，缩放后容易发虚。这里用 3Dmol 的投影把线段画到
// 屏幕，并用 NDC 深度让靠前的原子遮住线，保持与原生 3D 场景一致的遮挡关系。
function molEnsureLineOverlay(host) {
  if (!host) return null;
  let cv = host.querySelector(".mol-line-overlay");
  if (cv) return cv;
  cv = document.createElement("canvas");
  cv.className = "mol-line-overlay";
  cv.style.position = "absolute";
  cv.style.left = "0";
  cv.style.top = "0";
  cv.style.width = "100%";
  cv.style.height = "100%";
  cv.style.zIndex = "1";
  cv.style.pointerEvents = "none";
  host.appendChild(cv);
  return cv;
}

function molBatchScreen(v, pts, off) {
  if (!pts || !pts.length || !v || typeof v.modelToScreen !== "function") return [];
  try {
    const scr = v.modelToScreen(pts) || [];
    return scr.map(function (p) {
      if (!p || !isFinite(p.x) || !isFinite(p.y)) return null;
      return { x: p.x - off.x, y: p.y - off.y };
    });
  } catch (err) {
    return pts.map(function () { return null; });
  }
}

function molLocalScreen(v, host, pos, off) {
  if (!v || typeof v.modelToScreen !== "function") return null;
  try {
    const p = v.modelToScreen(pos);
    if (!p || !isFinite(p.x) || !isFinite(p.y)) return null;
    return { x: p.x - off.x, y: p.y - off.y };
  } catch (err) { return null; }
}

// 按 3Dmol 使用的列主序矩阵把模型点变成 clip 坐标。
// 直接取 clip 的 z/w 做插值，避免由 NDC 反推 w 时的投影假设误差。
function molApplyMat4(e, p) {
  return {
    x: e[0]*p.x + e[4]*p.y + e[8]*p.z + e[12],
    y: e[1]*p.x + e[5]*p.y + e[9]*p.z + e[13],
    z: e[2]*p.x + e[6]*p.y + e[10]*p.z + e[14],
    w: e[3]*p.x + e[7]*p.y + e[11]*p.z + e[15]
  };
}
function molProjectClip(v, pos) {
  if (!v || !v.camera || !pos) return null;
  try {
    let p = { x: pos.x, y: pos.y, z: pos.z };
    const me = v.modelGroup && v.modelGroup.matrixWorld && v.modelGroup.matrixWorld.elements;
    if (me) p = molApplyMat4(me, p);
    // 同一个相机矩阵下复用逆矩阵，避免每条线端点都重新求逆。
    let ie = v.camera._molClipInv;
    const mw = v.camera.matrixWorld && v.camera.matrixWorld.elements;
    if (mw) {
      const src = v.camera._molClipInvSrc;
      let same = !!(ie && src && src.length === mw.length);
      if (same) {
        for (let i = 0; i < mw.length; i++) {
          if (src[i] !== mw[i]) { same = false; break; }
        }
      }
      if (!same) {
        const inv = v.camera.matrixWorldInverse;
        if (!inv || typeof inv.getInverse !== "function") return null;
        inv.getInverse(v.camera.matrixWorld);
        ie = inv.elements.slice();
        v.camera._molClipInv = ie;
        v.camera._molClipInvSrc = mw.slice();
      }
    } else {
      ie = v.camera.matrixWorldInverse && v.camera.matrixWorldInverse.elements;
    }
    if (!ie) return null;
    p = molApplyMat4(ie, p);
    const pr = v.camera.projectionMatrix && v.camera.projectionMatrix.elements;
    if (!pr) return null;
    const c = molApplyMat4(pr, p);
    if (!isFinite(c.z) || !isFinite(c.w) || Math.abs(c.w) < 1e-12) return null;
    return { z: c.z, w: c.w };
  } catch (err) { return null; }
}
// 相机空间深度（NDC z）：越靠近相机越小，用于判断原子是否挡在线前面。
function molProjectDepth(v, pos) {
  const c = molProjectClip(v, pos);
  return c ? c.z / c.w : null;
}
function molClipMix(a, b, t) {
  if (!a) return b;
  if (!b) return a;
  return { z: a.z + (b.z - a.z) * t, w: a.w + (b.w - a.w) * t };
}
function molClipDepth(a, b, t) {
  const c = molClipMix(a, b, t);
  if (!c) return 0;
  if (Math.abs(c.w) > 1e-12) return c.z / c.w;
  if (a && b) {
    const da = a.w ? a.z / a.w : 0, db = b.w ? b.z / b.w : 0;
    return da + (db - da) * t;
  }
  return 0;
}

// 把世界方向换算到模型局部方向：modelGroup 可能有旋转/缩放，
// 直接用世界轴去偏移模型坐标会让屏幕半径和深度都算错。
function molModelDirection(v, dx, dy, dz) {
  const e = v && v.modelGroup && v.modelGroup.matrixWorld && v.modelGroup.matrixWorld.elements;
  if (!e) return { x: dx, y: dy, z: dz };
  const m00 = e[0], m01 = e[4], m02 = e[8];
  const m10 = e[1], m11 = e[5], m12 = e[9];
  const m20 = e[2], m21 = e[6], m22 = e[10];
  const det = m00*(m11*m22-m12*m21) - m01*(m10*m22-m12*m20) + m02*(m10*m21-m11*m20);
  if (!isFinite(det) || Math.abs(det) < 1e-12) return { x: dx, y: dy, z: dz };
  const i00 = (m11*m22-m12*m21)/det, i01 = (m02*m21-m01*m22)/det, i02 = (m01*m12-m02*m11)/det;
  const i10 = (m12*m20-m10*m22)/det, i11 = (m00*m22-m02*m20)/det, i12 = (m02*m10-m00*m12)/det;
  const i20 = (m10*m21-m11*m20)/det, i21 = (m01*m20-m00*m21)/det, i22 = (m00*m11-m01*m10)/det;
  return {
    x: i00*dx + i01*dy + i02*dz,
    y: i10*dx + i11*dy + i12*dz,
    z: i20*dx + i21*dy + i22*dz
  };
}

// 相机矩阵列 0/1 是屏幕右/上，列 2 指向相机。换算到模型局部后，
// 用右/上半径探针求精确屏幕半径，用朝向相机的半径探针求可见表面深度。
function molOccluderDirs(v) {
  const ce = v && v.camera && v.camera.matrixWorld && v.camera.matrixWorld.elements;
  if (!ce) return null;
  return {
    right: molModelDirection(v, ce[0], ce[1], ce[2]),
    up: molModelDirection(v, ce[4], ce[5], ce[6]),
    front: molModelDirection(v, ce[8], ce[9], ce[10])
  };
}

function molDisplayAtomRadius(atom, style) {
  if (style && typeof style.radius === "number" && style.radius > 0) return style.radius;
  if (style && typeof style.scale === "number" && style.scale > 0) {
    return molDefaultRadius(atom && atom.elem) * style.scale;
  }
  return molDefaultRadius(atom && atom.elem);
}

// 遮挡体统一表示为屏幕线段：原子是零长度线段，键是有长度的线段。
// r 为屏幕像素半径；ca/cb 是轴线中心、fa/fb 是朝相机前表面的齐次深度。
function molLineOccluders(v, host, off) {
  const items = [];
  const dirs = molOccluderDirs(v);
  const front = dirs ? dirs.front : { x: 0, y: 0, z: 1 };
  function addItem(center, radius, sa, sb, ca, cb, fa, fb, key) {
    items.push({ center: center, radius: radius, sa: sa, sb: sb,
                 ca: ca, cb: cb, fa: fa, fb: fb, key: key });
  }
  // 可见原子：按当前显示位置与显示半径遮挡；已删除/隐藏的原子不遮挡。
  if (molAtomsVisible) {
    (molAllCurrentAtoms() || []).forEach(function (atom) {
      if (!molAtomVisible(atom)) return;
      const style = atom && atom.style && atom.style.sphere;
      if (style && style.hidden) return;
      const p = molAtomDisplayPos(atom);
      if (!p) return;
      const s = molLocalScreen(v, host, p, off);
      const c = molProjectClip(v, p);
      if (!s || !c) return;
      const r = molDisplayAtomRadius(atom, style);
      const fp = { x: p.x + front.x*r, y: p.y + front.y*r, z: p.z + front.z*r };
      const f = molProjectClip(v, fp);
      if (!f) return;
      addItem(p, r, s, s, c, c, f, f);
    });
  }
  // 可见键：按屏幕线段遮挡，遵守全局显示开关与逐键样式。
  if (molBondsVisible) {
    molEachBond(function (bond, low, high) {
      if (!molAtomVisible(low) || !molAtomVisible(high)) return;
      const st = MC.bondStyles[molBondKey(bond)];
      if (molBondOrderValue(st, bond, low, high) === 0) return;
      const radius = (st && typeof st.radius === "number" ? st.radius : molBondRadius);
      if (!(radius > 1e-4)) return;
      const a = molAtomDisplayPos(low), b = molAtomDisplayPos(high);
      if (!a || !b) return;
      const sa = molLocalScreen(v, host, a, off), sb = molLocalScreen(v, host, b, off);
      const ca = molProjectClip(v, a), cb = molProjectClip(v, b);
      if (!sa || !sb || !ca || !cb) return;
      const fpa = { x: a.x + front.x*radius, y: a.y + front.y*radius, z: a.z + front.z*radius };
      const fpb = { x: b.x + front.x*radius, y: b.y + front.y*radius, z: b.z + front.z*radius };
      const fa = molProjectClip(v, fpa), fb = molProjectClip(v, fpb);
      if (!fa || !fb) return;
      const mid = { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, z: (a.z + b.z) / 2 };
      addItem(mid, radius, sa, sb, ca, cb, fa, fb, molBondKey(bond));
    });
  }
  if (!items.length) return [];

  // 批量投影半径探针：中心与屏幕右/上半径点。
  const samples = [], meta = [];
  const right = dirs ? dirs.right : { x: 1, y: 0, z: 0 };
  const up = dirs ? dirs.up : { x: 0, y: 1, z: 0 };
  items.forEach(function (it) {
    const c = it.center, r = it.radius;
    meta.push(samples.length);
    samples.push(c);
    samples.push({ x: c.x + right.x*r, y: c.y + right.y*r, z: c.z + right.z*r });
    samples.push({ x: c.x + up.x*r, y: c.y + up.y*r, z: c.z + up.z*r });
  });
  const scr = molBatchScreen(v, samples, off);
  return items.map(function (it, i) {
    const base = meta[i], s0 = scr[base];
    let r = 0;
    for (let k = 1; k <= 2; k++) {
      const q = scr[base + k];
      if (!q || !s0) continue;
      const dx = q.x - s0.x, dy = q.y - s0.y;
      r = Math.max(r, Math.sqrt(dx * dx + dy * dy));
    }
    if (!(r > 0)) r = 2;
    return { ax: it.sa.x, ay: it.sa.y, bx: it.sb.x, by: it.sb.y,
             r: Math.min(r + 1, 80), key: it.key,
             ca: it.ca, cb: it.cb, fa: it.fa, fb: it.fb };
  });
}

// 线段与圆的参数交点，用来给遮挡判定补上几何边界断点。
function molSegCircleTs(ax, ay, bx, by, cx, cy, r) {
  const dx = bx - ax, dy = by - ay;
  const fx = ax - cx, fy = ay - cy;
  const a = dx * dx + dy * dy;
  if (!(a > 1e-12)) return [];
  const b = 2 * (fx * dx + fy * dy);
  const c = fx * fx + fy * fy - r * r;
  const disc = b * b - 4 * a * c;
  if (disc < 0) return [];
  const sq = Math.sqrt(disc);
  return [(-b - sq) / (2 * a), (-b + sq) / (2 * a)];
}
// 线段与“屏幕线段 + 半径”胶囊体的交点参数。
function molOccluderBreakTs(o, ax, ay, bx, by, pad) {
  const rr = o.r + (pad || 0);
  const vx = o.bx - o.ax, vy = o.by - o.ay;
  const len2 = vx * vx + vy * vy;
  if (!(len2 > 1e-9)) return molSegCircleTs(ax, ay, bx, by, o.ax, o.ay, rr);
  const dx = bx - ax, dy = by - ay;
  const ox = ax - o.ax, oy = ay - o.ay;
  const cross0 = ox * vy - oy * vx;
  const crossD = dx * vy - dy * vx;
  const lim = rr * Math.sqrt(len2);
  const out = [];
  function dotU(t) {
    return ((ox + dx * t) * vx + (oy + dy * t) * vy) / len2;
  }
  // 胶囊两侧的平行边：cross(P-A, V) = ±rr·|V|，且投影落在轴段内。
  [lim, -lim].forEach(function (target) {
    if (Math.abs(crossD) < 1e-12) return;
    const t = (target - cross0) / crossD;
    if (t >= 0 && t <= 1) {
      const u = dotU(t);
      if (u >= 0 && u <= 1) out.push(t);
    }
  });
  // 两端圆帽。
  molSegCircleTs(ax, ay, bx, by, o.ax, o.ay, rr).forEach(function (t) {
    if (t >= 0 && t <= 1 && dotU(t) <= 0) out.push(t);
  });
  molSegCircleTs(ax, ay, bx, by, o.bx, o.by, rr).forEach(function (t) {
    if (t >= 0 && t <= 1 && dotU(t) >= 1) out.push(t);
  });
  return out;
}

function molOcclusionGrid(occluders) {
  const CELL = 40;
  const grid = {};
  occluders.forEach(function (o) {
    const r = o.r + 4;
    const x0 = Math.min(o.ax, o.bx), x1 = Math.max(o.ax, o.bx);
    const y0 = Math.min(o.ay, o.by), y1 = Math.max(o.ay, o.by);
    for (let gx = Math.floor((x0 - r) / CELL); gx <= Math.floor((x1 + r) / CELL); gx++) {
      for (let gy = Math.floor((y0 - r) / CELL); gy <= Math.floor((y1 + r) / CELL); gy++) {
        const key = gx + "," + gy;
        if (!grid[key]) grid[key] = [];
        grid[key].push(o);
      }
    }
  });
  return {
    hit: function (x, y, depth, pad, skipKey) {
      const list = grid[Math.floor(x / CELL) + "," + Math.floor(y / CELL)] || [];
      const extra = pad || 0;
      for (let i = 0; i < list.length; i++) {
        const o = list[i];
        if (skipKey && o.key === skipKey) continue;
        const vx = o.bx - o.ax, vy = o.by - o.ay;
        const len2 = vx * vx + vy * vy;
        let u = 0;
        if (len2 > 1e-9) u = Math.max(0, Math.min(1, ((x - o.ax) * vx + (y - o.ay) * vy) / len2));
        const dx = x - (o.ax + vx * u), dy = y - (o.ay + vy * u);
        const rr = o.r + extra;
        if (dx * dx + dy * dy > rr * rr) continue;
        const centerClip = molClipMix(o.ca, o.cb, u);
        const frontClip = molClipMix(o.fa, o.fb, u);
        if (!centerClip || !frontClip) continue;
        // 球/键横截面越靠边缘，可见前表面越深；深度同样在 clip 空间插值，
        // 不能再对 NDC z 做线性插值，否则透视下会把表面算得离相机过近/过远。
        const q = Math.min(1, Math.sqrt(dx * dx + dy * dy) / Math.max(o.r, 1e-3));
        const bulge = Math.sqrt(Math.max(0, 1 - q * q));
        const surfaceClip = molClipMix(centerClip, frontClip, bulge);
        const surfaceDepth = Math.abs(surfaceClip.w) > 1e-12
          ? surfaceClip.z / surfaceClip.w : NaN;
        if (!isFinite(surfaceDepth)) continue;
        if (surfaceDepth < depth - 1e-4) return true;
      }
      return false;
    },
    // 线段进入/离开遮挡体投影的参数断点，并在每个投影区间内部补采样点。
    // 平行线擦过球体时，前后关系可能只在区间中间反转；仅采端点仍会漏判。
    breaks: function (ax, ay, bx, by, pad, skipKey) {
      const ts = [];
      occluders.forEach(function (o) {
        if (skipKey && o.key === skipKey) return;
        const roots = [];
        molOccluderBreakTs(o, ax, ay, bx, by, pad).forEach(function (t) {
          if (t > 0 && t < 1) roots.push(t);
        });
        roots.sort(function (a, b) { return a - b; });
        const uniq = [];
        roots.forEach(function (t) {
          if (!uniq.length || Math.abs(t - uniq[uniq.length - 1]) > 1e-6) uniq.push(t);
        });
        uniq.forEach(function (t, i) {
          ts.push(t);
          if (i + 1 < uniq.length) {
            const t2 = uniq[i + 1];
            [0.25, 0.5, 0.75].forEach(function (f) { ts.push(t + (t2 - t) * f); });
          } else {
            // 只有一个根时，线段可能从 0 或 1 就在遮挡体内，两侧都补采样。
            ts.push(t / 2);
            ts.push((t + 1) / 2);
          }
        });
      });
      ts.sort(function (a, b) { return a - b; });
      const out = [];
      ts.forEach(function (t) {
        if (t > 0 && t < 1 && (!out.length || Math.abs(t - out[out.length - 1]) > 1e-6)) out.push(t);
      });
      return out;
    }
  };
}

// 覆盖层用的是 3Dmol 内部的投影矩阵。3Dmol 的旋转（rotationGroup.quaternion）
// 在 show() 中更新 scene，但某些旋转路径（按钮/快捷键/animated rotate）回调
// 触发时矩阵尚未完全刷新，偶发“原子已转、晶格仍在旧位置”。投影前强制刷新
// 一次矩阵链并让 molProjectClip 的逆矩阵缓存失效，保证两条路径用同一份姿态。
function molRefreshViewMatrices(v) {
  if (!v) return;
  try {
    if (v.scene && v.scene.updateMatrixWorld) v.scene.updateMatrixWorld();
    if (v.camera && v.camera.updateMatrixWorld) v.camera.updateMatrixWorld();
    if (v.camera && v.camera.matrixWorldInverse &&
        typeof v.camera.matrixWorldInverse.getInverse === "function" &&
        v.camera.matrixWorld) {
      v.camera.matrixWorldInverse.getInverse(v.camera.matrixWorld);
      v.camera._molClipInv = v.camera.matrixWorldInverse.elements.slice();
      v.camera._molClipInvSrc = v.camera.matrixWorld.elements.slice();
    }
  } catch (err) { /* 矩阵刷新失败只影响遮挡精度，不影响重画 */ }
}

// 视图变化后的统一同步：晶格线、测量线、DOM 标签与坐标轴指示器。
// 同步在 show() 返回前完成，因此截图、导出等紧接着读取覆盖层画布也能拿到最新内容。
// show() 内部会再触发 viewChangeCallback，用重入保护合并为一次，避免每次拖拽
// 都重复做遮挡计算（大结构里这部分开销明显）。
let _molOverlaySyncing = false;
function molSyncViewOverlays() {
  if (_molOverlaySyncing) return;
  const v = (typeof MC !== "undefined") && MC.viewer;
  const host = $("molCanvas");
  if (!v || !host) return;
  _molOverlaySyncing = true;
  try {
    molRefreshViewMatrices(v);
    try { molDrawAxisGizmo(); } catch (err) { /* 单个覆盖层失败不影响其他层 */ }
    try { molDrawLineOverlay(); } catch (err) { /* 同上 */ }
    try { molUpdateLabelOverlay(); } catch (err) { /* 同上 */ }
  } finally {
    _molOverlaySyncing = false;
  }
}

function molDrawLineOverlay() {
  const v = (typeof MC !== "undefined") && MC.viewer;
  const host = $("molCanvas");
  if (!v || !host) return;
  // 直接调用（如窗口 resize、样式改动）也要用最新矩阵。
  molRefreshViewMatrices(v);
  const cv = molEnsureLineOverlay(host);
  if (!cv) return;
  const W = host.clientWidth || 0, H = host.clientHeight || 0;
  if (!W || !H) return;
  const dpr = Math.max(1, Math.min(3, window.devicePixelRatio || 1));
  const bw = Math.round(W * dpr), bh = Math.round(H * dpr);
  if (cv.width !== bw || cv.height !== bh) { cv.width = bw; cv.height = bh; }
  const ctx = cv.getContext("2d");
  if (!ctx) return;
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, W, H);
  const lines = (MC.cellLines || []).concat(MC.measureLines || [], MC.bondHighlightLines || []);
  if (!lines.length) return;
  const off = molFitCanvasOffset(v, host);
  const grid = molOcclusionGrid(molLineOccluders(v, host, off));
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  lines.forEach(function (line) {
    const a = molLocalScreen(v, host, line.start, off);
    const b = molLocalScreen(v, host, line.end, off);
    if (!a || !b) return;
    const ca = molProjectClip(v, line.start);
    const cb = molProjectClip(v, line.end);
    if (!ca || !cb) return;
    const len = Math.sqrt((b.x - a.x) * (b.x - a.x) + (b.y - a.y) * (b.y - a.y));
    const len3 = molVecLen(molVecSub(line.end, line.start));
    if (!(len > 0.5) || !(len3 > 1e-6)) return;
    ctx.lineWidth = molLineStrokeWidth(line.radius);
    // 遮挡体投影边界作为参数断点强制采样，避免平行线擦边时漏判。
    const pad = ctx.lineWidth / 2 + 1;
    const splits = grid.breaks(a.x, a.y, b.x, b.y, pad, line.key);
    ctx.strokeStyle = line.color || "#0000FF";
    const pattern = (line.pattern && line.pattern.length >= 2)
      ? line.pattern : [line.dashLength || 0.35, line.gapLength || 0.15];
    const period = pattern.reduce(function (sum, n) { return sum + Math.max(0, n); }, 0);
    const count = line.dashed && period > 0
      ? Math.min(4000, Math.max(1, Math.round(len3 / period))) : 0;
    function strokeRange(t0, t1) {
      const steps = Math.max(2, Math.ceil((t1 - t0) * len / 1.5));
      const ts = [];
      for (let i = 0; i <= steps; i++) ts.push(t0 + (t1 - t0) * i / steps);
      splits.forEach(function (t) {
        if (t > t0 + 1e-6 && t < t1 - 1e-6) ts.push(t);
      });
      ts.sort(function (p, q) { return p - q; });
      let run = [];
      function flush() {
        if (run.length >= 2) {
          ctx.beginPath();
          ctx.moveTo(run[0].x, run[0].y);
          for (let j = 1; j < run.length; j++) ctx.lineTo(run[j].x, run[j].y);
          ctx.stroke();
        }
        run = [];
      }
      for (let i = 0; i < ts.length; i++) {
        if (i && Math.abs(ts[i] - ts[i - 1]) < 1e-7) continue;
        const t = ts[i];
        const x = a.x + (b.x - a.x) * t;
        const y = a.y + (b.y - a.y) * t;
        // 选中键高亮始终置顶：跳过深度遮挡，保证重合键/被大球包住的短键也能看见。
        // 测量线与晶胞线仍按深度判定，保持与 3D 场景一致的遮挡关系。
        if (!line.noOcclude) {
          const depth = molClipDepth(ca, cb, t);
          // 把线宽的一半也算进遮挡判定，round 线帽边缘不会压到前方原子/键上。
          if (grid.hit(x, y, depth, pad, line.key)) { flush(); continue; }
        }
        run.push({ x: x, y: y });
      }
      flush();
    }
    if (!line.dashed || !count) strokeRange(0, 1);
    else {
      for (let u = 0; u < count; u++) {
        let cursor = u * period;
        for (let k = 0; k + 1 < pattern.length; k += 2) {
          const on = Math.max(0, pattern[k]), off = Math.max(0, pattern[k + 1]);
          const t0 = cursor / len3, t1 = (cursor + on) / len3;
          if (t1 > 0 && t0 < 1) strokeRange(Math.max(0, t0), Math.min(1, t1));
          cursor += on + off;
        }
      }
    }
  });
}

// 兼容原有调用点：返回记录对象而非 3Dmol sprite，清理统一走 molRemoveLabel。
function molAddLabel(viewer, text, spec) {
  if (!viewer || !spec || !spec.position) return null;
  const host = $("molCanvas");
  const overlay = molEnsureLabelOverlay(host);
  if (!overlay) return null;
  const el = document.createElement("div");
  el.className = "mol-dom-label" + (spec.className ? " " + spec.className : "");
  if (spec.html) el.innerHTML = spec.html;
  else el.textContent = String(text);
  el.style.position = "absolute";
  el.style.left = "0px";
  el.style.top = "0px";
  el.style.transform = "translate(-50%, -50%)";
  el.style.whiteSpace = "pre";
  el.style.pointerEvents = "none";
  el.style.userSelect = "none";
  el.style.lineHeight = "1";
  el.style.font = molLabelFontCss(spec);
  el.style.color = spec.fontColor || "#000000";
  overlay.appendChild(el);
  const label = {
    el: el,
    text: String(text),
    pos: {
      x: Number(spec.position.x) || 0,
      y: Number(spec.position.y) || 0,
      z: Number(spec.position.z) || 0
    },
    spec: Object.assign({}, spec)
  };
  molPositionLabel(label, host, viewer);
  return label;
}
// 固定原子的锁图标：周期表/坐标弹窗中选择 Selective dynamics 的 x/y/z 后，
// 在被固定的原子上方叠加一个红色锁，表示该原子坐标被固定。
// 扩胞模型里同一原胞原子会出现多份，用 index % 原胞原子数映射回原胞序号。
const MOL_FIXED_LOCK_SVG = '<svg viewBox="0 0 24 24" aria-hidden="true">' +
  '<rect x="4.5" y="10" width="15" height="11" rx="2.2"/>' +
  '<path d="M8 10V7a4 4 0 0 1 8 0v3"/></svg>';
function molDrawFixedLabels() {
  if (!(MC.fixedLabels || []).length && !Object.keys(MC.atomFixed || {}).length) return;
  molClearLabels(MC.fixedLabels);
  if (!MC.viewer) return;
  const base = (MC.sourceFrames && MC.sourceFrames[0]) || [];
  const nBase = base.length;
  molAllCurrentAtoms().forEach(function (atom) {
    if (!atom || MC.atomDeleted[molSelKey(atom.model, atom.index)]) return;
    let k = molSelKey(atom.model, atom.index);
    let flag = MC.atomFixed[k];
    if (!flag && nBase && Number.isInteger(atom.index) && (atom.model === undefined || atom.model === 0)) {
      k = molSelKey(0, atom.index % nBase);
      flag = MC.atomFixed[k];
    }
    if (!flag || !(flag.x || flag.y || flag.z)) return;
    const p = molAtomDisplayPos(atom);
    const label = molAddLabel(MC.viewer, "lock", {
      position: { x: p.x, y: p.y + 0.5, z: p.z },
      inFront: true, showBackground: false,
      fontColor: "#d81b60", fontSize: MOL_LABEL_FONT_DEFAULT,
      font: MOL_FONT_FAMILIES[0].value, borderThickness: 0,
      className: "mol-fixed-lock", html: MOL_FIXED_LOCK_SVG
    });
    if (label) MC.fixedLabels.push(label);
  });
}
const MOL_CELL_LABEL_SPECS = [
  { text: "o", color: "#000000" },
  { text: "a", color: "#FF0000" },
  { text: "b", color: "#00FF00" },
  { text: "c", color: "#0000FF" }
];
function molFontLabel(v) {
  const hit = MOL_LABEL_FONTS.filter(function (f) { return f.value === v; })[0];
  return hit ? tx(hit.label) : (v || MOL_FONT_FAMILIES[0].value);
}
function molCanvasFont(weight, size, family) {
  const f = family || MOL_FONT_FAMILIES[0].value;
  const italic = /^\s*italic\s+/i.test(f);
  return weight + (italic ? " italic" : "") + " " + size + "px " + f.replace(/^\s*italic\s+/i, "");
}
// 字重跟随字体选择：普通字体 400，字体族名含 Bold 的别名才用 700。
// 显式传入 bold 时以调用方为准。
function molFontWeight(family, bold) {
  if (typeof bold === "boolean") return bold ? "700" : "400";
  return /bold/i.test(family || MOL_FONT_FAMILIES[0].value) ? "700" : "400";
}
// 旧存档中的 "italic …" 只在 canvas 路径有效；统一迁移到共享的斜体字体族
function molNormalizeFontFamily(v) {
  return typeof v === "string" && /^\s*italic\s+/i.test(v) ? MOL_ITALIC_SERIF_FAMILY : v;
}
let molAxisStyle = {
  radius: 0.06, headRatio: 1.618, opacity: 1, length: 0.3,
  fontSize: MOL_LABEL_FONT_DEFAULT, fontFamily: MOL_AXIS_FONT_DEFAULT,
  colors: ["#FF0000", "#00FF00", "#0000FF"]
};
// 测量标注样式：点击原子显示的元素名/距离/角度标签，以及相邻选中原子之间的连线。
// 默认字号 14、连线颜色 #ADFF2F、虚线连线且采用点划线；可在空白处右键“样式设置 → 测量”分组中即时调整。
let molMeasureStyle = {
  fontSize: MOL_LABEL_FONT_DEFAULT, fontColor: "#87CEFA", fontFamily: MOL_MEASURE_FONT_DEFAULT,
  lineRadius: 0.015, lineColor: "#ADFF2F",
  lineDashed: true, lineDashPattern: "dashdot",
  lineDashLength: 0.30, lineGapLength: 0.08
};
// gizmo 可见圆：半径 = 轴长滑杆上限对应的绘制半径 + x/y/z 标签占用长度。
// 画布半径取该值，保证任意旋转角度下最长轴的端点与标签都落在圆内，不被边缘裁切/遮挡。
const MOL_AXIS_LEN_MAX = 0.4;                                   // = MOL_STYLE_FIELDS AxisLength.max
const MOL_AXIS_R_SCALE = 160;                                   // 轴长 → 绘制半径映射
const MOL_AXIS_R_MAX = MOL_AXIS_LEN_MAX * MOL_AXIS_R_SCALE;      // 64：最长轴绘制半径
const MOL_AXIS_LABEL_OFFSET = 16;                               // 标签圆心外移轴端点的距离
const MOL_AXIS_LABEL_LEN = MOL_AXIS_LABEL_OFFSET + 8;            // 24：标签外移 + 半字高
const MOL_GIZMO_VISIBLE_R = MOL_AXIS_R_MAX + MOL_AXIS_LABEL_LEN; // 88：可见圆半径
// CSS 边长 = 可见圆直径 + 4px 抗锯齿余量；后备像素至少 3×（高清屏按 DPR 提升）保证文字清晰。
const MOL_GIZMO_SIZE = Math.ceil(MOL_GIZMO_VISIBLE_R * 2) + 4;   // 180
// 键级：auto 按元素与连接原子数推断；0 隐藏、1 单键、1.5 虚线、2/3 多键、
// 4 芳香键（3Dmol aromaticStyle: circle，与 1.5 的虚线明确区分）。
const MOL_BOND_ORDER_MIN = 0;
const MOL_BOND_ORDER_MAX = 4;
const MOL_BOND_ORDER_STEP = 0.5;
const MOL_BOND_ORDER_OPTIONS = [
  { key: "auto", label: "自动" },
  { key: "0", label: "0（隐藏）" },
  { key: "1", label: "1" },
  { key: "1.5", label: "1.5（虚线）" },
  { key: "2", label: "2" },
  { key: "3", label: "3" },
  { key: "4", label: "4（芳香）" }
];
// 常见元素典型价态，用于“自动”键级推断；未列出的元素按 1 价处理。
const MOL_ELEMENT_VALENCE = {
  H: 1, Li: 1, Na: 1, K: 1, Rb: 1, Cs: 1, F: 1, Cl: 1, Br: 1, I: 1,
  Be: 2, Mg: 2, Ca: 2, Sr: 2, Ba: 2, Zn: 2, Cd: 2, Hg: 2, Cu: 2, Ni: 2,
  Co: 3, Fe: 3, Mn: 2, Cr: 3, V: 3, Ti: 4, Sn: 4, Pb: 4,
  B: 3, Al: 3, Ga: 3, In: 3, N: 3, P: 5, As: 3, Sb: 3,
  O: 2, S: 6, Se: 2, Te: 2, C: 4, Si: 4, Ge: 4
};
// 等值面默认配色：正值青色、负值橙红；右键/长按等值面可即时修改。
// 原浅黄/淡红在白色画布上过于接近背景，密度看起来像“没显示”，故改用对比度更高的颜色。
const MOL_ISO_POS_COLOR_DEFAULT = "#26c6da";
const MOL_ISO_NEG_COLOR_DEFAULT = "#ff8a65";
const MOL_ISO_OPACITY_DEFAULT = 0.72;
let molIsoPosColor = MOL_ISO_POS_COLOR_DEFAULT;
let molIsoNegColor = MOL_ISO_NEG_COLOR_DEFAULT;
// 等值面阈值/透明度统一由“等值面设置”弹窗控制；正负值均为正数幅度，绘制时再取负号。
let molIsoOpacity = MOL_ISO_OPACITY_DEFAULT;
let molIsoPosValue = 0.02;
let molIsoNegValue = 0.02;

// “样式设置”弹窗字段：分组、标签、取值范围与实时生效函数。
// 这些条目可在页面 UI 直接调整，改动即时生效，无需重启服务。
const MOL_STYLE_GROUPS = [
  { key: "bond", label: "外观", fields: [
    { key: "DepthCue", label: "深度雾", min: 0, max: 1, step: 0.01,
      get: function () { return molDepthCue; },
      set: function (v) { molDepthCue = v; molApplyDepthCue(); } },
    { key: "CellAxesVisible", label: "显示坐标轴", type: "bool",
      get: function () { return molAxisVisible; },
      set: function (v) { molAxisVisible = v; molRedrawAxes(); } },
    { key: "CellWrapMode", id: "molStCellWrapMode", label: "显示样式", type: "select",
      options: [{ key: "as-is", label: "原样" }, { key: "inside", label: "内部" }],
      get: function () { return molCellStyle.wrapMode; },
      set: function (v) {
        molCellStyle.wrapMode = v === "inside" ? "inside" : "as-is";
        molApplySupercellModel();
        molRedrawCell();
      } },
    { key: "AtomsVisible", label: "显示原子", type: "bool",
      get: function () { return molAtomsVisible; },
      set: function (v) { molAtomsVisible = v; molApplyVisibility(); } },
    { key: "AtomRadius", id: "molStAtomRadius", label: "原子大小", min: 0.05, max: 0.8, step: 0.01,
      get: function () { return molAtomRadius || MOL_DEFAULT_ATOM_RADIUS; },
      set: function (v) {
        molAtomRadius = Math.abs(v - MOL_DEFAULT_ATOM_RADIUS) < 1e-9 ? 0 : v;
        MC.atomStyles = {};
        molApplyGlobalAtomStyle();
      } },
    { key: "AtomColor", id: "molStAtomColor", label: "原子颜色", type: "color",
      get: function () { return molAtomColor || MOL_DEFAULT_ATOM_COLOR; },
      set: function (v) {
        molAtomColor = String(v).toLowerCase() === MOL_DEFAULT_ATOM_COLOR ? "" : v;
        MC.atomStyles = {};
        molApplyGlobalAtomStyle();
      } }
  ] },
  { key: "bonds", label: "键", fields: [
    { key: "BondsVisible", label: "显示键", type: "bool",
      get: function () { return molBondsVisible; },
      set: function (v) { molBondsVisible = v; molApplyVisibility(); } },
    { key: "BondOrder", id: "molStBondOrder", label: "键级", type: "select",
      options: MOL_BOND_ORDER_OPTIONS,
      get: function () { return molBondOrderOverride ? String(molBondOrder) : "auto"; },
      set: function (v) {
        molClearBondOverrides();
        if (v === "auto") {
          molBondOrderOverride = false;
        } else {
          const order = molClampBondOrder(v);
          molBondOrder = order === null ? 1 : order;
          molBondOrderOverride = true;
        }
        molApplyBondRadius();
      } },
    { key: "BondRadius", id: "molPickBondRadius", label: "键粗", min: 0.02, max: 0.30, step: 0.01,
      get: function () { return molBondRadius; },
      set: function (v) { molClearBondOverrides(); molBondRadius = v; molApplyBondRadius(); } },
    { key: "BondColorMode", id: "molPickBondColorMode", label: "键颜色模式", type: "select",
      options: [{ key: "element", label: "按元素" }, { key: "custom", label: "自定义" }],
      get: function () { return molBondColor ? "custom" : "element"; },
      set: function (v) {
        molClearBondOverrides();
        molBondColor = v === "custom" ? (molBondColor || "#9aa4b2") : "";
        molApplyBondRadius();
        molSyncStyleFields();
      } },
    { key: "BondColor", id: "molPickBondColor", label: "键颜色", type: "color",
      get: function () { return molBondColor || "#9aa4b2"; },
      // “按元素”模式下颜色框只作占位展示；恢复默认时不得把占位色写成全局色。
      set: function (v) {
        if (!molBondColor) return;
        molClearBondOverrides();
        molBondColor = v;
        molApplyBondRadius();
        molSyncStyleFields();
      } }
  ] },
  { key: "cell", label: "晶格", fields: [
    { key: "CellLabels", label: "晶格标记", type: "bool",
      get: function () { return molCellStyle.labels; },
      set: function (v) { molCellStyle.labels = v; molRedrawCell(); } },
    { key: "CellFontSize", label: "标记字号", min: 8, max: 40, step: 1,
      get: function () { return molCellStyle.fontSize; },
      set: function (v) { molCellStyle.fontSize = v; molRedrawCell(); } },
    { key: "CellDashed", id: "molStCellDashed", label: "晶格样式", type: "select",
      options: [{ key: "none", label: "无" }, { key: "solid", label: "实线" }, { key: "dashed", label: "虚线" }],
      get: function () {
        return !molCellStyle.visible ? "none" : (molCellStyle.dashed ? "dashed" : "solid");
      },
      set: function (v) {
        molCellStyle.visible = v !== "none";
        molCellStyle.dashed = v === "dashed";
        molRedrawCell();
        molSyncStyleFields();
      } },
    { key: "CellDashPattern", id: "molStCellDashPattern", label: "虚线样式", type: "select",
      options: MOL_CELL_DASH_PATTERNS,
      visibleWhen: function () { return molCellStyle.visible && molCellStyle.dashed; },
      get: function () { return molCellStyle.dashPattern; },
      set: function (v) { molCellStyle.dashPattern = v; molRedrawCell(); } },
    { key: "CellRadius", label: "晶格线宽", min: 0.001, max: 0.05, step: 0.001,
      get: function () { return molCellStyle.radius; },
      set: function (v) { molCellStyle.radius = v; molRedrawCell(); } },
    { key: "CellColor", label: "晶格颜色", type: "color",
      get: function () { return molCellStyle.color; },
      set: function (v) { molCellStyle.color = v; molRedrawCell(); } },
    { key: "CellRepeatA", label: "范围A", inline: "repeat", min: 1, max: MOL_CELL_REPEAT_MAX, step: 1,
      get: function () { return molCellStyle.repeat[0]; },
      set: function (v) { molCellStyle.repeat[0] = Math.max(1, Math.round(v)); molApplySupercellModel(); molRedrawCell(); molSyncStyleFields(); } },
    { key: "CellRepeatB", label: "范围B", inline: "repeat", min: 1, max: MOL_CELL_REPEAT_MAX, step: 1,
      get: function () { return molCellStyle.repeat[1]; },
      set: function (v) { molCellStyle.repeat[1] = Math.max(1, Math.round(v)); molApplySupercellModel(); molRedrawCell(); molSyncStyleFields(); } },
    { key: "CellRepeatC", label: "范围C", inline: "repeat", min: 1, max: MOL_CELL_REPEAT_MAX, step: 1,
      get: function () { return molCellStyle.repeat[2]; },
      set: function (v) { molCellStyle.repeat[2] = Math.max(1, Math.round(v)); molApplySupercellModel(); molRedrawCell(); molSyncStyleFields(); } }
  ] },
  { key: "axis", label: "坐标轴", fields: [
    { key: "AxisLength", label: "轴长度", min: 0.06, max: 0.4, step: 0.01,
      get: function () { return molAxisStyle.length; },
      set: function (v) { molAxisStyle.length = v; molRedrawAxes(); } },
    { key: "AxisRadius", label: "轴半径", min: 0.05, max: 0.15, step: 0.005,
      get: function () { return molAxisStyle.radius; },
      set: function (v) { molAxisStyle.radius = v; molRedrawAxes(); } },
    { key: "AxisHeadRatio", label: "箭头比例", min: 1.62, max: 3.8, step: 0.01,
      get: function () { return molAxisStyle.headRatio; },
      set: function (v) { molAxisStyle.headRatio = v; molRedrawAxes(); } },
    { key: "AxisOpacity", label: "轴透明度", min: 0, max: 1, step: 0.01,
      get: function () { return molAxisStyle.opacity; },
      set: function (v) { molAxisStyle.opacity = v; molRedrawAxes(); } },
    { key: "AxisFontSize", label: "标签字号", min: 8, max: 40, step: 1,
      get: function () { return molAxisStyle.fontSize; },
      set: function (v) { molAxisStyle.fontSize = v; molRedrawAxes(); } },
    { key: "AxisFont", label: "轴标签字体", type: "font", options: MOL_LABEL_FONTS,
      get: function () { return molAxisStyle.fontFamily; },
      set: function (v) { molAxisStyle.fontFamily = v; molRedrawAxes(); } }
  ] },
  { key: "axisColor", label: "轴颜色", fields: [
    { key: "AxisColorA", label: "X轴颜色", type: "color",
      get: function () { return molAxisStyle.colors[0]; },
      set: function (v) { molAxisStyle.colors[0] = v; molRedrawAxes(); } },
    { key: "AxisColorB", label: "Y轴颜色", type: "color",
      get: function () { return molAxisStyle.colors[1]; },
      set: function (v) { molAxisStyle.colors[1] = v; molRedrawAxes(); } },
    { key: "AxisColorC", label: "Z轴颜色", type: "color",
      get: function () { return molAxisStyle.colors[2]; },
      set: function (v) { molAxisStyle.colors[2] = v; molRedrawAxes(); } }
  ] },
  { key: "iso", label: "等值面", fields: [
    { key: "IsoOpacity", id: "molStIsoOpacity", label: "透明度", min: 0.05, max: 1, step: 0.05,
      get: function () { return molIsoOpacity; },
      set: function (v) { molIsoOpacity = v; scheduleMolDensityUpdate(); } },
    { key: "IsoPos", id: "molStIsoPos", label: "正值", min: 0.001, max: 1, step: 0.001,
      get: function () { return molIsoPosValue; },
      set: function (v) { molIsoPosValue = v; scheduleMolDensityUpdate(); } },
    { key: "IsoPosColor", id: "molStIsoPosColor", label: "正值颜色", type: "color",
      get: function () { return molIsoPosColor; },
      set: function (v) { molIsoPosColor = v; scheduleMolDensityUpdate(); } },
    { key: "IsoNeg", id: "molStIsoNeg", label: "负值", min: 0.001, max: 1, step: 0.001,
      get: function () { return molIsoNegValue; },
      set: function (v) { molIsoNegValue = v; scheduleMolDensityUpdate(); } },
    { key: "IsoNegColor", id: "molStIsoNegColor", label: "负值颜色", type: "color",
      get: function () { return molIsoNegColor; },
      set: function (v) { molIsoNegColor = v; scheduleMolDensityUpdate(); } }
  ] },
  { key: "measure", label: "测量", fields: [
    { key: "MeasureFontSize", label: "标注字号", min: 8, max: 40, step: 1,
      get: function () { return molMeasureStyle.fontSize; },
      set: function (v) { molMeasureStyle.fontSize = v; molRedrawMeasure(); } },
    { key: "MeasureFontColor", label: "标注颜色", type: "color",
      get: function () { return molMeasureStyle.fontColor; },
      set: function (v) { molMeasureStyle.fontColor = v; molRedrawMeasure(); } },
    { key: "MeasureFontFamily", label: "标注字体", type: "font",
      options: MOL_LABEL_FONTS,
      get: function () { return molMeasureStyle.fontFamily; },
      set: function (v) { molMeasureStyle.fontFamily = v; molRedrawMeasure(); } },
    { key: "MeasureLineDashed", label: "虚线连线", type: "bool",
      get: function () { return molMeasureStyle.lineDashed; },
      set: function (v) {
        molMeasureStyle.lineDashed = v;
        molRedrawMeasure();
        molSyncStyleFields();
      } },
    { key: "MeasureDashPattern", id: "molStMeasureDashPattern", label: "虚线样式", type: "select",
      options: MOL_CELL_DASH_PATTERNS,
      visibleWhen: function () { return !!molMeasureStyle.lineDashed; },
      get: function () { return molMeasureStyle.lineDashPattern; },
      set: function (v) { molMeasureStyle.lineDashPattern = v; molRedrawMeasure(); } },
    { key: "MeasureLineRadius", label: "连线粗细", min: 0.001, max: 0.05, step: 0.001,
      get: function () { return molMeasureStyle.lineRadius; },
      set: function (v) { molMeasureStyle.lineRadius = v; molRedrawMeasure(); } },
    { key: "MeasureLineColor", label: "连线颜色", type: "color",
      get: function () { return molMeasureStyle.lineColor; },
      set: function (v) { molMeasureStyle.lineColor = v; molRedrawMeasure(); } }
  ] }
];
const MOL_STYLE_FIELDS = MOL_STYLE_GROUPS.reduce(function (all, g) {
  return all.concat(g.fields);
}, []);
MOL_STYLE_FIELDS.forEach(function (f) {
  f.id = f.id || ("molSt" + f.key);
  f.def = f.get();
});

function molHexColor(v) {
  if (typeof v === "number") return "#" + ("000000" + v.toString(16)).slice(-6);
  return String(v || "#000000").slice(0, 7);
}

// 默认原子样式方案（来源见下）：
// · 颜色：参考 Materials Studio 的元素配色（MS 内置 CPK 色表，H 白 / C 灰 / N 蓝 / O 红 / S 黄 / Fe 橙），
//   为浅色背景把 H 等极亮色略微压暗，避免白底上完全看不见；
// · 半径：VESTA 的 atomic radii（金属/共价半径，单位 Å），球棍图按 VESTA 规则取 40%，
//   夹在 0.10–0.60 Å；VESTA 手册：球棍图的球半径 = 实际原子半径 × 40%。
const MOL_ATOM_COLORS = {
  H:"#dfe4ea", He:"#b3e3f5", Li:"#a066d9", Be:"#7acb00", B:"#e3a0a0", C:"#828282",
  N:"#3050f8", O:"#ff0d0d", F:"#7fbf50", Ne:"#80d1e3", Na:"#9154dd", Mg:"#5fbf00",
  Al:"#9f8a8a", Si:"#d0a878", P:"#f08a1a", S:"#e6d400", Cl:"#2fbf5f", Ar:"#6ab7cf",
  K:"#7f45c0", Ca:"#35b000", Ti:"#9aa2ab", V:"#8d93a0", Cr:"#7482b4", Mn:"#9a6fbe",
  Fe:"#e06633", Co:"#c96a86", Ni:"#45a045", Cu:"#b87939", Zn:"#6b78a8", Ga:"#b08080",
  Ge:"#6f8f8f", As:"#a873cf", Se:"#d98a00", Br:"#a33b3b", Kr:"#64abc4", Rb:"#7f3fba",
  Sr:"#25c000", Y:"#80d8d8", Zr:"#80c8c8", Nb:"#6bb0bb", Mo:"#54aaaa", Tc:"#459a9a",
  Ru:"#2d9090", Rh:"#227f8c", Pd:"#157089", Ag:"#a8b0b8", Cd:"#d0b585", In:"#a87b79",
  Sn:"#7f9090", Sb:"#9f6bb8", Te:"#c07b00", I:"#8a008a", Xe:"#5aa0b8", Cs:"#6b3aa8",
  Ba:"#20bd00", La:"#70c8ee", Ce:"#d8d8a8", Pr:"#b5d8a8", Nd:"#9fd8a8", Sm:"#8fd8a8",
  Eu:"#7fd8a8", Gd:"#6fd8a8", Tb:"#5fd8a8", Dy:"#52d8a8", Ho:"#44d0a0", Er:"#38c890",
  Tm:"#30bd78", Yb:"#28b060", Lu:"#22a858", Hf:"#5ab4e0", Ta:"#5aa0e0", W:"#3a90c8",
  Re:"#3f80a8", Os:"#3c7096", Ir:"#2f6488", Pt:"#9fa6bb", Au:"#d0a62c", Hg:"#a6aec4",
  Tl:"#a86b5e", Pb:"#707681", Bi:"#9f66b8", Po:"#a06200", At:"#8a6058", Rn:"#5a98aa",
  Th:"#2ab0e0", U:"#1f9fe0", Np:"#1f8fd8", Pu:"#1f7fc8"
};
const MOL_ATOM_RADII = {
  H:0.37, He:0.32, Li:1.52, Be:1.12, B:0.85, C:0.77, N:0.75, O:0.73, F:0.71, Ne:0.71,
  Na:1.86, Mg:1.60, Al:1.43, Si:1.18, P:1.10, S:1.04, Cl:0.99, Ar:0.98, K:2.27, Ca:1.97,
  Sc:1.62, Ti:1.47, V:1.36, Cr:1.28, Mn:1.27, Fe:1.24, Co:1.26, Ni:1.24, Cu:1.28, Zn:1.34,
  Ga:1.41, Ge:1.37, As:1.21, Se:1.16, Br:1.14, Kr:1.03, Rb:2.48, Sr:2.15, Y:1.78, Zr:1.60,
  Nb:1.46, Mo:1.39, Tc:1.36, Ru:1.34, Rh:1.34, Pd:1.37, Ag:1.44, Cd:1.51, In:1.67, Sn:1.50,
  Sb:1.41, Te:1.37, I:1.33, Xe:1.08, Cs:2.65, Ba:2.17, La:1.87, Ce:1.82, Pr:1.82, Nd:1.81,
  Sm:1.80, Eu:1.99, Gd:1.79, Tb:1.76, Dy:1.75, Ho:1.74, Er:1.73, Tm:1.72, Yb:1.94, Lu:1.72,
  Hf:1.56, Ta:1.46, W:1.39, Re:1.37, Os:1.35, Ir:1.36, Pt:1.39, Au:1.44, Hg:1.51, Tl:1.70,
  Pb:1.75, Bi:1.70, Po:1.40, At:1.50, Rn:1.50, Th:1.80, U:1.75, Np:1.75, Pu:1.75
};
// 新增原子用的元素信息：[符号, 英文名, 中文名]。
const MOL_ELEMENTS = [
  ["H","Hydrogen","氢"], ["He","Helium","氦"], ["Li","Lithium","锂"], ["Be","Beryllium","铍"],
  ["B","Boron","硼"], ["C","Carbon","碳"], ["N","Nitrogen","氮"], ["O","Oxygen","氧"],
  ["F","Fluorine","氟"], ["Ne","Neon","氖"], ["Na","Sodium","钠"], ["Mg","Magnesium","镁"],
  ["Al","Aluminum","铝"], ["Si","Silicon","硅"], ["P","Phosphorus","磷"], ["S","Sulfur","硫"],
  ["Cl","Chlorine","氯"], ["Ar","Argon","氩"], ["K","Potassium","钾"], ["Ca","Calcium","钙"],
  ["Sc","Scandium","钪"], ["Ti","Titanium","钛"], ["V","Vanadium","钒"], ["Cr","Chromium","铬"],
  ["Mn","Manganese","锰"], ["Fe","Iron","铁"], ["Co","Cobalt","钴"], ["Ni","Nickel","镍"],
  ["Cu","Copper","铜"], ["Zn","Zinc","锌"], ["Ga","Gallium","镓"], ["Ge","Germanium","锗"],
  ["As","Arsenic","砷"], ["Se","Selenium","硒"], ["Br","Bromine","溴"], ["Kr","Krypton","氪"],
  ["Rb","Rubidium","铷"], ["Sr","Strontium","锶"], ["Y","Yttrium","钇"], ["Zr","Zirconium","锆"],
  ["Nb","Niobium","铌"], ["Mo","Molybdenum","钼"], ["Tc","Technetium","锝"], ["Ru","Ruthenium","钌"],
  ["Rh","Rhodium","铑"], ["Pd","Palladium","钯"], ["Ag","Silver","银"], ["Cd","Cadmium","镉"],
  ["In","Indium","铟"], ["Sn","Tin","锡"], ["Sb","Antimony","锑"], ["Te","Tellurium","碲"],
  ["I","Iodine","碘"], ["Xe","Xenon","氙"], ["Cs","Cesium","铯"], ["Ba","Barium","钡"],
  ["La","Lanthanum","镧"], ["Ce","Cerium","铈"], ["Pr","Praseodymium","镨"], ["Nd","Neodymium","钕"],
  ["Pm","Promethium","钷"], ["Sm","Samarium","钐"], ["Eu","Europium","铕"], ["Gd","Gadolinium","钆"],
  ["Tb","Terbium","铽"], ["Dy","Dysprosium","镝"], ["Ho","Holmium","钬"], ["Er","Erbium","铒"],
  ["Tm","Thulium","铥"], ["Yb","Ytterbium","镱"], ["Lu","Lutetium","镥"], ["Hf","Hafnium","铪"],
  ["Ta","Tantalum","钽"], ["W","Tungsten","钨"], ["Re","Rhenium","铼"], ["Os","Osmium","锇"],
  ["Ir","Iridium","铱"], ["Pt","Platinum","铂"], ["Au","Gold","金"], ["Hg","Mercury","汞"],
  ["Tl","Thallium","铊"], ["Pb","Lead","铅"], ["Bi","Bismuth","铋"], ["Po","Polonium","钋"],
  ["At","Astatine","砹"], ["Rn","Radon","氡"], ["Ac","Actinium","锕"], ["Th","Thorium","钍"],
  ["Pa","Protactinium","镤"], ["U","Uranium","铀"], ["Np","Neptunium","镎"], ["Pu","Plutonium","钚"]
];
// 周期表位置：键为 0–17 的列号，后两行分别是镧系/锕系。
const MOL_PERIODIC_ROWS = [
  {0:"H",17:"He"},
  {0:"Li",1:"Be",12:"B",13:"C",14:"N",15:"O",16:"F",17:"Ne"},
  {0:"Na",1:"Mg",12:"Al",13:"Si",14:"P",15:"S",16:"Cl",17:"Ar"},
  {0:"K",1:"Ca",2:"Sc",3:"Ti",4:"V",5:"Cr",6:"Mn",7:"Fe",8:"Co",9:"Ni",10:"Cu",11:"Zn",12:"Ga",13:"Ge",14:"As",15:"Se",16:"Br",17:"Kr"},
  {0:"Rb",1:"Sr",2:"Y",3:"Zr",4:"Nb",5:"Mo",6:"Tc",7:"Ru",8:"Rh",9:"Pd",10:"Ag",11:"Cd",12:"In",13:"Sn",14:"Sb",15:"Te",16:"I",17:"Xe"},
  {0:"Cs",1:"Ba",2:"La",3:"Hf",4:"Ta",5:"W",6:"Re",7:"Os",8:"Ir",9:"Pt",10:"Au",11:"Hg",12:"Tl",13:"Pb",14:"Bi",15:"Po",16:"At",17:"Rn"},
  {2:"La",3:"Ce",4:"Pr",5:"Nd",6:"Pm",7:"Sm",8:"Eu",9:"Gd",10:"Tb",11:"Dy",12:"Ho",13:"Er",14:"Tm",15:"Yb",16:"Lu"},
  {2:"Ac",3:"Th",4:"Pa",5:"U",6:"Np",7:"Pu"}
];
function molElementInfo(sym) {
  const s = String(sym || "");
  return MOL_ELEMENTS.find(function (e) { return e[0].toLowerCase() === s.toLowerCase(); }) || null;
}
function molResolveElement(text) {
  const raw = String(text || "").trim();
  if (!raw) return null;
  const low = raw.toLowerCase();
  const hit = MOL_ELEMENTS.find(function (e) {
    return e[0].toLowerCase() === low || e[1].toLowerCase() === low || e[2] === raw;
  });
  return hit ? hit[0] : null;
}
// VESTA elements.ini 中的 atomic radius（金属/共价半径，Å）；球棍图按 40% 显示球半径。
function molElemKey(elem) {
  const s = String(elem || "").trim();
  return s ? s.charAt(0).toUpperCase() + s.slice(1).toLowerCase() : "";
}
function molDefaultColor(elem) {
  return MOL_ATOM_COLORS[molElemKey(elem)] || "#9aa4b2";
}
function molDefaultRadius(elem) {
  const r = MOL_ATOM_RADII[molElemKey(elem)];
  return Math.min(0.6, Math.max(0.1, (typeof r === "number" ? r : 0.9) * 0.4));
}

function molApplyDefaultAtomStyle() {
  if (!MC.viewer) return;
  // 3Dmol 的 setStyle 会先清空整组原子样式，后续 addStyle 才是在此基础上叠加。
  MC.viewer.setStyle({}, { stick: { radius: MOL_BOND_RADIUS },
    sphere: { color: "#9aa4b2", radius: molDefaultRadius("") } });
  Object.keys(MOL_ATOM_RADII).forEach(function (elem) {
    MC.viewer.addStyle({ elem: elem }, {
      sphere: { color: molDefaultColor(elem), radius: molDefaultRadius(elem) }
    });
  });
  molRedrawSupercell();
}

// 全局原子大小/颜色：先统一覆盖到所有原子（用显式默认值而非 undefined，避免
// 未知元素在 3Dmol 内留下空样式），再把保持“按元素”的项逐元素写回。
function molApplyGlobalAtomStyle() {
  if (!MC.viewer) return;
  MC.viewer.addStyle({}, { sphere: {
    color: molAtomColor || MOL_DEFAULT_ATOM_COLOR,
    radius: molAtomRadius || MOL_DEFAULT_ATOM_RADIUS
  } });
  if (!molAtomColor || !molAtomRadius) {
    Object.keys(MOL_ATOM_RADII).forEach(function (elem) {
      const sp = {};
      if (!molAtomColor) sp.color = molDefaultColor(elem);
      if (!molAtomRadius) sp.radius = molDefaultRadius(elem);
      MC.viewer.addStyle({ elem: elem }, { sphere: sp });
    });
  }
  molApplyVisibility();
}

// 深度雾（Depth cue）强度 0–1：0 关闭；>0 时 fogStart 从 0.4 线性降到 0，
// fogEnd 从 1 降到 0.5，数值越大远处原子被雾遮得越明显。
function molApplyDepthCue() {
  if (!MC.viewer) return;
  const s = Math.min(1, Math.max(0, Number(molDepthCue) || 0));
  if (s <= 0) {
    MC.viewer.enableFog(false);
    return;
  }
  MC.viewer.enableFog({ fogStart: 0.4 * (1 - s), fogEnd: 1 - 0.5 * s });
  MC.viewer.render();
}

function molAxisSpec(color) {
  return {
    color: color, radius: molAxisStyle.radius, radiusRatio: molAxisStyle.headRatio,
    opacity: molAxisStyle.opacity
  };
}

function molCellRepeat() {
  const r = molCellStyle.repeat || [1, 1, 1];
  return [0, 1, 2].map(function (i) {
    const n = Math.round(Number(r[i]) || 1);
    return Math.max(1, Math.min(MOL_CELL_REPEAT_MAX, n));
  });
}
// 超晶胞第 (a,b,c) 个格点：A/B/C 三个方向分别按 repeat 数扩展。
function molCellCorner(cell, a, b, c) {
  const o = MC.cellOrigin || { x: 0, y: 0, z: 0 };
  return {
    x: o.x + cell[0][0] * a + cell[1][0] * b + cell[2][0] * c,
    y: o.y + cell[0][1] * a + cell[1][1] * b + cell[2][1] * c,
    z: o.z + cell[0][2] * a + cell[1][2] * b + cell[2][2] * c
  };
}
// 每个方向逐段画格线：既画超晶胞外框，也画隔开每个单胞的内部线。
function molCellEdges(n) {
  const edges = [];
  for (let b = 0; b <= n[1]; b++) for (let c = 0; c <= n[2]; c++)
    for (let a = 0; a < n[0]; a++) edges.push([[a, b, c], [a + 1, b, c]]);
  for (let a = 0; a <= n[0]; a++) for (let c = 0; c <= n[2]; c++)
    for (let b = 0; b < n[1]; b++) edges.push([[a, b, c], [a, b + 1, c]]);
  for (let a = 0; a <= n[0]; a++) for (let b = 0; b <= n[1]; b++)
    for (let c = 0; c < n[2]; c++) edges.push([[a, b, c], [a, b, c + 1]]);
  return edges;
}

function drawMolCell(cell) {
  MC.cellLines = [];
  if (cell && cell.length >= 3 && molCellStyle.visible !== false) {
    molCellEdges(molCellRepeat()).forEach(function (edge) {
      const dashed = !!molCellStyle.dashed;
      MC.cellLines.push({
        start: molCellCorner(cell, edge[0][0], edge[0][1], edge[0][2]),
        end: molCellCorner(cell, edge[1][0], edge[1][1], edge[1][2]),
        radius: molCellStyle.radius,
        color: molCellStyle.color,
        dashed: dashed,
        pattern: molCellDashPattern(molCellStyle.dashPattern)
      });
    });
  }
  // 原点 O 与三条晶胞向量末端的 A/B/C 标注（DOM 覆盖层节点，与 canvas 线段分开
  // 存到 MC.cellLabels，清理走 molClearLabels）。扩胞后仍标在原始单胞上。
  // 必须先移除旧的 DOM 节点再置空；多帧轨迹加载完成时会再调一次 drawMolCell，
  // 直接置空会让上一轮的 o/a/b/c 标签残留、重叠。
  molClearLabels(MC.cellLabels);
  if (molCellStyle.labels && cell && cell.length >= 3) {
    const ends = [
      { x: 0, y: 0, z: 0 },
      { x: cell[0][0] || 0, y: cell[0][1] || 0, z: cell[0][2] || 0 },
      { x: cell[1][0] || 0, y: cell[1][1] || 0, z: cell[1][2] || 0 },
      { x: cell[2][0] || 0, y: cell[2][1] || 0, z: cell[2][2] || 0 }
    ];
    MOL_CELL_LABEL_SPECS.forEach(function (spec, i) {
      try {
        const label = molAddLabel(MC.viewer, spec.text, {
          position: ends[i], inFront: true, showBackground: false,
          font: MOL_CELL_LABEL_FONT, fontSize: molCellStyle.fontSize,
          fontColor: spec.color, borderThickness: 0
        });
        if (label) MC.cellLabels.push(label);
      } catch (err) { /* 忽略标签失败 */ }
    });
  }
  return MC.cellLines;
}

// 超晶胞：直接把原胞扩成 3Dmol 原生模型（原子和键都由 3Dmol 渲染），
// 不再为每个平移单胞逐个 addSphere/addCylinder —— 后者在大超晶胞下会产生上万个
// 独立 shape，非常卡顿。原胞原子 index 保持不变，逐原子/逐键样式与存档仍有效。
function molClearSupercellCopies() {
  if (MC.viewer && MC.viewer.removeShape) {
    (MC.cellCopies || []).forEach(function (s) {
      try { MC.viewer.removeShape(s); } catch (err) { /* 忽略 */ }
    });
  }
  MC.cellCopies = [];
}
function molShiftPos(pos, off) {
  return { x: pos.x + off.x, y: pos.y + off.y, z: pos.z + off.z };
}

// 把原子按晶胞周期折回原胞内部（分数坐标取 [0,1)），用于“显示样式 → 内部”。
// 折回后原有键不再可靠，统一清空交给 molEnsureBondGrid 按距离重建。
function molWrapFramesToCell(frames, cell) {
  const m = [[cell[0][0], cell[1][0], cell[2][0]],
             [cell[0][1], cell[1][1], cell[2][1]],
             [cell[0][2], cell[1][2], cell[2][2]]];
  const inv = molInv3(m);
  if (!inv) return frames;
  const o = MC.cellOrigin || { x: 0, y: 0, z: 0 };
  return (frames || []).map(function (base) {
    return (base || []).map(function (atom) {
      const copy = Object.assign({}, atom);
      const f = [0, 0, 0];
      const dx = atom.x - o.x, dy = atom.y - o.y, dz = atom.z - o.z;
      for (let k = 0; k < 3; k++) f[k] = inv[k][0]*dx + inv[k][1]*dy + inv[k][2]*dz;
      for (let k = 0; k < 3; k++) f[k] -= Math.floor(f[k]);
      copy.x = o.x + m[0][0]*f[0] + m[0][1]*f[1] + m[0][2]*f[2];
      copy.y = o.y + m[1][0]*f[0] + m[1][1]*f[1] + m[1][2]*f[2];
      copy.z = o.z + m[2][0]*f[0] + m[2][1]*f[1] + m[2][2]*f[2];
      copy.bonds = [];
      copy.bondOrder = [];
      return copy;
    });
  });
}

// 按共价半径 + 0.45 Å 容差补齐缺失的键：扩胞后连接超晶胞边界两侧，
// “内部”模式折回后重建被原坐标拆散的键。网格分桶避免 O(N²) 全扫描。
function molEnsureBondGrid(atoms) {
  if (!atoms || !atoms.length) return;
  const CUT = 6.5;  // 覆盖半径表最大组合 + 容差
  const buckets = Object.create(null);
  const key = function (x, y, z) {
    return Math.floor(x/CUT) + "," + Math.floor(y/CUT) + "," + Math.floor(z/CUT);
  };
  atoms.forEach(function (a, i) {
    const k = key(a.x, a.y, a.z);
    (buckets[k] || (buckets[k] = [])).push(i);
  });
  const radius = function (a) { return MOL_ATOM_RADII[molElemKey(a.elem)] || 0.9; };
  atoms.forEach(function (a, i) {
    const ix = Math.floor(a.x/CUT), iy = Math.floor(a.y/CUT), iz = Math.floor(a.z/CUT);
    for (let dx = -1; dx <= 1; dx++) for (let dy = -1; dy <= 1; dy++) for (let dz = -1; dz <= 1; dz++) {
      const list = buckets[(ix+dx)+","+(iy+dy)+","+(iz+dz)];
      if (!list) continue;
      list.forEach(function (j) {
        if (j <= i) return;
        if ((a.bonds || []).indexOf(j) >= 0) return;
        const b = atoms[j];
        const ddx = b.x-a.x, ddy = b.y-a.y, ddz = b.z-a.z;
        const d2 = ddx*ddx + ddy*ddy + ddz*ddz;
        if (d2 < 0.01) return;
        const t = radius(a) + radius(b) + 0.45;
        if (d2 >= t*t) return;
        a.bonds.push(j); a.bondOrder.push(1);
        b.bonds.push(i); b.bondOrder.push(1);
      });
    }
  });
}

// 由原胞帧生成扩胞帧：每个晶格平移点复制一套原子，键索引同步偏移到新数组。
function molExpandFrames(frames, cell, n) {
  const offsets = [];
  for (let i = 0; i < n[0]; i++) for (let j = 0; j < n[1]; j++) for (let k = 0; k < n[2]; k++) {
    offsets.push({
      x: cell[0][0]*i + cell[1][0]*j + cell[2][0]*k,
      y: cell[0][1]*i + cell[1][1]*j + cell[2][1]*k,
      z: cell[0][2]*i + cell[1][2]*j + cell[2][2]*k
    });
  }
  return (frames || []).map(function (base) {
    const out = [];
    offsets.forEach(function (off) {
      (base || []).forEach(function (atom, ai) {
        const copy = {};
        Object.keys(atom).forEach(function (key) {
          if (key === "style" || key === "bondStyles" || key === "intersectionShape" ||
              key === "bonds" || key === "bondOrder" || key === "clickable" ||
              key === "hoverable" || key === "callback") return;
          copy[key] = atom[key];
        });
        const shift = out.length - ai;
        copy.x = (Number(atom.x) || 0) + off.x;
        copy.y = (Number(atom.y) || 0) + off.y;
        copy.z = (Number(atom.z) || 0) + off.z;
        copy.index = out.length;
        copy.serial = out.length;
        copy.bonds = (atom.bonds || []).map(function (j) { return j + shift; });
        copy.bondOrder = (atom.bondOrder || []).slice();
        out.push(copy);
      });
    });
    return out;
  });
}

// 把扩胞后的原子写回模型。只在超晶胞数改变或结构重新打开时调用。
function molApplySupercellModel() {
  if (!MC.viewer || !MC.sourceFrames || !MC.cell || MC.cell.length < 3) return;
  const models = molViewerModels();
  if (!models.length) return;
  const n = molCellRepeat();
  const base = molCellStyle.wrapMode === "inside"
    ? molWrapFramesToCell(MC.sourceFrames, MC.cell) : MC.sourceFrames;
  const expanded = molExpandFrames(base, MC.cell, n);
  expanded.forEach(function (atoms) { molEnsureBondGrid(atoms); });
  const model = models[0];
  MC.bondBaseOrders = {};
  if (model.frames && model.frames.length) {
    model.frames = expanded;
    const idx = Math.max(0, Math.min(expanded.length - 1, MC.index || 0));
    model.atoms = expanded[idx] || expanded[0] || [];
    if (MC.viewer.setFrame) MC.viewer.setFrame(idx);
  } else {
    model.atoms = expanded[0] || [];
  }
  model.molObj = null;
  MC.pickedCellRepeat = n.slice();

  // 样式走 3Dmol 原生管线；自定义覆盖按 index 重新写入（原胞 index 不变）。
  molApplyDefaultAtomStyle();
  // 扩胞会重建 model.atoms 并重置样式，全局原子大小/颜色必须在其后重新叠加。
  molApplyGlobalAtomStyle();
  Object.keys(MC.atomStyles || {}).forEach(function (key) {
    const s = MC.atomStyles[key];
    if (s) MC.viewer.addStyle(molSelectorAllFrames(s), { sphere: { color: s.color, radius: s.radius } });
  });
  molApplyBondRadius();
  molApplyVisibility();
  molApplyAtomEdits();
  if (Object.keys(MC.atomEdits || {}).length) MC.viewer.addStyle({}, {});
  if (MC.viewer.setClickable) MC.viewer.setClickable({}, true, molOnAtomClick);
  molRebuildBondPickShapes();
  if ((MC.pickAtoms || []).length || (MC.pickBonds || []).length) molRefreshPicksForFrame();
  molDrawMeasure();
  molDrawFixedLabels();
  MC.viewer.render();
}

// 兼容原有调用点：扩胞走原生模型后无需重画副本，只重渲染一次即可。
function molRedrawSupercell() {
  if (MC.viewer) MC.viewer.render();
}

// 左上角坐标轴指示器：只取主 viewer 的旋转四元数（getView 索引 4–7），
// 不取平移/缩放，因此轴只跟随结构旋转，长度恒为固定像素值，不会穿过原子。
function molQuatRotateVec(q, v) {
  const x = q[0] || 0, y = q[1] || 0, z = q[2] || 0, w = (typeof q[3] === "number" ? q[3] : 1);
  const tx = 2 * (y*v[2] - z*v[1]);
  const ty = 2 * (z*v[0] - x*v[2]);
  const tz = 2 * (x*v[1] - y*v[0]);
  return {
    x: v[0] + w*tx + (y*tz - z*ty),
    y: v[1] + w*ty + (z*tx - x*tz),
    z: v[2] + w*tz + (x*ty - y*tx)
  };
}

// 三条单位轴经四元数旋转后投影到屏幕（x 右、y 上），返回相对中心的偏移与深度。
// 正交：三条轴在 2D 上一律归一到等长 R（不带深度缩放，读起来是“平面正交”指示器，
//       不再因投影缩短而呈现近大远小的透视感）；
// 透视：按深度 k=D/(D-z) 缩放（朝向观察者的一侧更长），再整体归一到半径 R 内，
//       避免标签被裁掉。切换“视角：正交/透视”按钮时两者形状明显不同。
function molGizmoAxisEnds(q, R) {
  const perspective = !MC || MC.ortho === false;
  const D = 3;
  const out = [[1,0,0], [0,1,0], [0,0,1]].map(function (v) {
    const r = molQuatRotateVec(q, v);
    // 归一化旋转结果：即使 getView 四元数带数值误差而非严格单位化，也保证端点 3D 长度恒为 1。
    const n = Math.sqrt(r.x*r.x + r.y*r.y + r.z*r.z) || 1;
    const x = r.x/n, y = r.y/n, z = r.z/n;
    const k = perspective ? D / Math.max(1, D - z) : 1;
    return { x: x*k*R, y: -y*k*R, z: z };
  });
  if (perspective) {
    let maxLen = 0;
    out.forEach(function (e) { maxLen = Math.max(maxLen, Math.sqrt(e.x*e.x + e.y*e.y)); });
    if (maxLen > R) {
      const f = R / maxLen;
      out.forEach(function (e) { e.x *= f; e.y *= f; });
    }
  } else {
    // 正交：每条轴按各自的屏幕方向归一到等长 R，消除投影造成的长短差。
    out.forEach(function (e) {
      const len = Math.sqrt(e.x*e.x + e.y*e.y);
      if (len > 1e-6) { e.x = e.x / len * R; e.y = e.y / len * R; }
    });
  }
  return out;
}

function molGizmoQuat() {
  if (!MC.viewer || !MC.viewer.getView) return [0, 0, 0, 1];
  try {
    const v = MC.viewer.getView();
    if (v && v.length >= 8) return [v[4], v[5], v[6], v[7]];
  } catch (err) { /* 忽略 */ }
  return [0, 0, 0, 1];
}

// 短轴（如正对 z 轴时投影长度≈0 的 z）不拉伸成假轴：轴线保持真实投影长度，
// 标签改放到其余轴标签之间角度最大的空白扇区，避免叠在圆心或其他标签上。
// 返回相对圆心的标签坐标，并保留 short 标记便于测试。
function molGizmoLabelPoints(ends, R) {
  const MIN_LEN = 11;
  const k = 1 + MOL_AXIS_LABEL_OFFSET / Math.max(R, 1);
  const pts = ends.map(function (e) {
    return { x: e.x * k, y: e.y * k, short: Math.sqrt(e.x * e.x + e.y * e.y) < MIN_LEN };
  });
  const used = pts.filter(function (p) { return !p.short; })
    .map(function (p) { return Math.atan2(p.y, p.x); });
  pts.forEach(function (p) {
    if (!p.short) return;
    let best = -Math.PI, bestGap = -1;
    for (let t = 0; t < 24; t++) {
      const a = -Math.PI + t * Math.PI / 12;
      let gap = Math.PI;
      used.forEach(function (u) {
        const da = Math.abs(Math.atan2(Math.sin(a - u), Math.cos(a - u)));
        if (da < gap) gap = da;
      });
      if (gap > bestGap) { bestGap = gap; best = a; }
    }
    const lr = Math.max(10, R * 0.55);
    p.x = Math.cos(best) * lr;
    p.y = Math.sin(best) * lr;
    used.push(best);
  });
  return pts;
}

// 坐标轴指示器：CSS 尺寸与后备像素常量见上方 MOL_GIZMO_SIZE / molGizmoScale。
let molGizmoPos = null;  // 用户拖动后的位置（相对画布左上角）；null = 默认左上角贴边
function molGizmoScale() {
  const dpr = (typeof window !== "undefined" && window.devicePixelRatio) || 1;
  return Math.max(3, Math.min(4, dpr));
}

function molEnsureGizmo() {
  const host = $("molCanvas");
  if (!host) return null;
  let cv = host.querySelector(".mol-axis-gizmo");
  if (cv) return cv;
  cv = document.createElement("canvas");
  cv.className = "mol-axis-gizmo";
  cv.id = "molAxisGizmo";
  const s = molGizmoScale();
  cv.width = Math.round(MOL_GIZMO_SIZE * s);
  cv.height = Math.round(MOL_GIZMO_SIZE * s);
  cv.dataset.scale = String(s);
  cv.style.width = MOL_GIZMO_SIZE + "px";
  cv.style.height = MOL_GIZMO_SIZE + "px";
  cv.setAttribute("role", "img");
  cv.title = tx("坐标轴设置");

  function place(x, y) {
    const maxX = Math.max(0, (host.clientWidth || (MOL_GIZMO_SIZE + 24)) - MOL_GIZMO_SIZE);
    const maxY = Math.max(0, (host.clientHeight || (MOL_GIZMO_SIZE + 24)) - MOL_GIZMO_SIZE);
    const nx = Math.max(0, Math.min(maxX, x));
    const ny = Math.max(0, Math.min(maxY, y));
    cv.style.left = nx + "px";
    cv.style.top = ny + "px";
    cv.style.bottom = "auto";
    host._gizmoPos = { left: nx, top: ny };
    molGizmoPos = host._gizmoPos;
  }
  const saved = host._gizmoPos || molGizmoPos;
  if (saved) place(saved.left, saved.top);
  else {
    // 默认停靠左上角并贴紧边框；CSS 初值一致，place() 会改写为具体 left/top 像素
    place(0, 0);
  }

  let drag = null;
  cv.addEventListener("pointerdown", function (ev) {
    if (ev.button !== 0) return;  // 右键仍打开“坐标轴设置”
    ev.preventDefault();
    ev.stopPropagation();
    drag = {
      x: ev.clientX, y: ev.clientY,
      left: parseFloat(cv.style.left) || 0, top: parseFloat(cv.style.top) || 0
    };
    cv.classList.add("dragging");
    if (cv.setPointerCapture) { try { cv.setPointerCapture(ev.pointerId); } catch (err) {} }
  });
  cv.addEventListener("pointermove", function (ev) {
    if (!drag) return;
    ev.preventDefault();
    place(drag.left + (ev.clientX - drag.x), drag.top + (ev.clientY - drag.y));
    // 拖动坐标轴指示器属于视图调整，即使晶胞未动也要允许存档
    molMarkViewDirty();
  });
  function endDrag() {
    if (!drag) return;
    drag = null;
    cv.classList.remove("dragging");
  }
  cv.addEventListener("pointerup", endDrag);
  cv.addEventListener("pointercancel", endDrag);
  cv.addEventListener("contextmenu", function (ev) {
    ev.preventDefault();
    ev.stopPropagation();
    molOpenContextHere(ev);
  });
  host.appendChild(cv);
  return cv;
}

// 画布尺寸变化后把指示器重新约束回可见区域。
function molClampGizmo() {
  const host = $("molCanvas");
  const cv = host && host.querySelector(".mol-axis-gizmo");
  if (!cv) return;
  const maxX = Math.max(0, (host.clientWidth || (MOL_GIZMO_SIZE + 24)) - MOL_GIZMO_SIZE);
  const maxY = Math.max(0, (host.clientHeight || (MOL_GIZMO_SIZE + 24)) - MOL_GIZMO_SIZE);
  const x = Math.max(0, Math.min(maxX, parseFloat(cv.style.left) || 0));
  const y = Math.max(0, Math.min(maxY, parseFloat(cv.style.top) || 0));
  cv.style.left = x + "px";
  cv.style.top = y + "px";
  host._gizmoPos = { left: x, top: y };
  molGizmoPos = host._gizmoPos;
}

function molHexRgba(hex, alpha) {
  const h = String(hex || "#000000").replace("#", "");
  const n = parseInt(h.length >= 6 ? h.slice(0, 6) : "000000", 16);
  return "rgba(" + ((n>>16)&255) + "," + ((n>>8)&255) + "," + (n&255) + "," + alpha + ")";
}

function molDrawAxisGizmo() {
  const cv = molEnsureGizmo();
  if (!cv || !cv.getContext) return;
  // 「样式设置 → 外观 → 显示坐标轴」关闭时隐藏指示器；开启后再恢复并继续重画。
  cv.style.display = molAxisVisible ? "" : "none";
  if (!molAxisVisible) return;
  const ctx = cv.getContext("2d");
  if (!ctx) return;
  const s = Number(cv.dataset.scale) || molGizmoScale();
  const W = MOL_GIZMO_SIZE, H = MOL_GIZMO_SIZE, cx = W/2, cy = H/2;
  const R = Math.max(10, Math.min(MOL_AXIS_R_MAX, molAxisStyle.length * MOL_AXIS_R_SCALE));
  // 不再给退化轴兜底拉伸：短轴按真实投影长度绘制，标签由 molGizmoLabelPoints
  // 移到旁边空白区域，避免把正对屏幕的轴画成假的长箭头。
  const ends = molGizmoAxisEnds(molGizmoQuat(), R);
  // 逻辑坐标按 CSS 像素绘制，由变换放大到高清后备像素。
  if (ctx.setTransform) ctx.setTransform(s, 0, 0, s, 0, 0);
  else if (ctx.scale) { ctx.save(); ctx.scale(s, s); }
  ctx.clearRect(0, 0, W, H);
  const labels = ["x", "y", "z"];
  const order = [0, 1, 2].sort(function (a, b) { return ends[a].z - ends[b].z; });
  const lw = Math.max(1.5, Math.min(5, molAxisStyle.radius * 30));
  const head = Math.max(6, Math.min(14, 6 * molAxisStyle.headRatio / 1.618));
  // 1) 先画三条轴线（按深度从远到近）；不垫白色描边，避免轴与箭头外圈出现白边。
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  order.forEach(function (i) {
    const e = ends[i];
    // 按深度从远到近淡出；透明度取自 0–1 滑杆，0 时完全不可见（不再设 alpha 下限）。
    const depthFade = 0.7 + 0.3 * Math.max(0, Math.min(1, (e.z + 1) / 2));
    const rgba = molHexRgba(molAxisStyle.colors[i],
      Math.min(1, Math.max(0, molAxisStyle.opacity * depthFade)));
    const ex = cx + e.x, ey = cy + e.y;
    const ang = Math.atan2(e.y, e.x);
    ctx.strokeStyle = rgba; ctx.fillStyle = rgba; ctx.lineWidth = lw;
    ctx.beginPath(); ctx.moveTo(cx, cy); ctx.lineTo(ex, ey); ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(ex, ey);
    ctx.lineTo(ex - head*Math.cos(ang - 0.42), ey - head*Math.sin(ang - 0.42));
    ctx.moveTo(ex, ey);
    ctx.lineTo(ex - head*Math.cos(ang + 0.42), ey - head*Math.sin(ang + 0.42));
    ctx.stroke();
  });
  // 2) 三个标签最后统一绘制；短轴标签挪到空白扇区，其余仍贴轴端外侧。
  const labelPts = molGizmoLabelPoints(ends, R);
  ctx.font = molCanvasFont(molFontWeight(molAxisStyle.fontFamily),
    molAxisStyle.fontSize, molAxisStyle.fontFamily);
  ctx.textAlign = "center"; ctx.textBaseline = "middle";
  order.forEach(function (i) {
    const p = labelPts[i];
    ctx.fillStyle = molHexRgba(molAxisStyle.colors[i], Math.min(1, Math.max(0, molAxisStyle.opacity)));
    ctx.fillText(labels[i], cx + p.x, cy + p.y);
  });
  if (!ctx.setTransform && ctx.restore) ctx.restore();
}

// 样式设置改动后即时重画晶胞棱；轴相关改动即时重画左上角指示器。
function molRedrawCell() {
  molClearSupercellCopies();
  if (!MC.viewer || !MC.cell) return;
  molClearLabels(MC.cellLabels);
  drawMolCell(MC.cell);
  molRedrawSupercell();
  MC.viewer.render();
}

function molRedrawAxes() { molDrawAxisGizmo(); }

// 正交 / 透视投影切换
function molSetProjection(ortho) {
  if (!MC.viewer) return;
  MC.ortho = !!ortho;
  MC.viewer.setProjection(MC.ortho ? "orthographic" : "perspective");
  const proj = $("molProj");
  if (proj) {
    const label = tx(MC.ortho ? "视角：正交" : "视角：透视");
    proj.title = label;
    proj.setAttribute("aria-label", label);
    const orthoIcon = $("molProjOrtho"), perspIcon = $("molProjPersp");
    if (orthoIcon) orthoIcon.classList.toggle("hidden", !MC.ortho);
    if (perspIcon) perspIcon.classList.toggle("hidden", MC.ortho);
  }
  MC.viewer.show();
  molDrawAxisGizmo();
  molMarkViewDirty();
}

// 沿选定坐标轴按选定角度旋转，方向按右手法则定义：右手拇指指向旋转轴正向，
// 四指弯曲方向为逆时针（从轴正向端朝原点看）。3Dmol 的正角四元数正是该方向，
// 故 sign = 1 为逆时针，sign = -1 为顺时针。
function molRotate(sign) {
  if (!MC.viewer) return;
  const axis = getMolAxis();
  const angle = getMolAngle();
  MC.viewer.rotate(sign * angle, axis, 0);
  MC.viewer.render();
  molRevealZoomCtl();
  molMarkViewDirty();
}
// 快捷键专用：绕屏幕坐标轴旋转视图。屏幕横向为 x、纵向为 y、朝向为 z；
// 上/下绕 x 轴，左/右绕 y 轴。轴向量取当前视图姿态下屏幕轴在世界坐标中的表示，
// 角度取工具栏设定值；只动相机，不改原子坐标与晶胞。
function molRotateViewScreen(axisName, sign) {
  if (!MC.viewer) return;
  const axes = molScreenAxes();
  const axis = axisName === "x" ? axes.right : axes.up;
  MC.viewer.rotate(sign * getMolAngle(), axis, 0);
  MC.viewer.render();
  molDrawAxisGizmo();
  molRevealZoomCtl();
  molMarkViewDirty();
}

// 原子拾取：左键选原子做距离/角度测量，右键打开单个原子的颜色/大小设置。
// 3×3 矩阵求逆，供分数坐标/笛卡尔坐标互转与折回晶胞内部使用。
function molInv3(m) {
  const a=m[0][0], b=m[0][1], c=m[0][2];
  const d=m[1][0], e=m[1][1], f=m[1][2];
  const g=m[2][0], h=m[2][1], i=m[2][2];
  const A=e*i-f*h, B=-(d*i-f*g), C=d*h-e*g;
  const det=a*A+b*B+c*C;
  if (Math.abs(det) < 1e-10) return null;
  return [[A/det, (c*h-b*i)/det, (b*f-c*e)/det],
          [B/det, (a*i-c*g)/det, -(a*f-c*d)/det],
          [C/det, -(a*h-b*g)/det, (a*e-b*d)/det]];
}

function molVecSub(a, b) { return { x: a.x-b.x, y: a.y-b.y, z: a.z-b.z }; }
function molVecAdd(a, b) { return { x: a.x+b.x, y: a.y+b.y, z: a.z+b.z }; }
function molVecMid(a, b) { return { x: (a.x+b.x)/2, y: (a.y+b.y)/2, z: (a.z+b.z)/2 }; }
function molVecLen(v) { return Math.sqrt(v.x*v.x + v.y*v.y + v.z*v.z); }
function molAtomPos(a) { return { x: a.x, y: a.y, z: a.z }; }
function molAtomKey(a) { return String(a && a.model) + ":" + String(a && a.index); }

// ---- 选中原子：点选/框选、变色标记、坐标编辑、删除与整体移动 ----
// 原子结构编辑仅允许纯结构文件：密度显示或多帧轨迹时禁用删除/移动/旋转/新增。
function molAtomEditBlockReason(add) {
  if (MC.volume) return tx(add ? "密度显示中不可新增原子" : "密度显示中不可编辑原子");
  if (MC.frames > 1) return tx(add ? "轨迹显示中不可新增原子" : "轨迹显示中不可编辑原子");
  return "";
}
function molSyncAtomEditButtons() {
  const b = $("molAddAtom");
  if (!b) return;
  const reason = molAtomEditBlockReason(true);
  b.disabled = !!reason;
  b.title = tx(reason ? reason : "增加原子");
  b.setAttribute("aria-label", b.title);
  const viewReason = molAtomEditBlockReason(false);
  const h = MC.atomHistory || { undo: [], redo: [] };
  [["molUndoEdit", h.undo.length, "撤销", "molUndoEditDrop"],
   ["molRedoEdit", h.redo.length, "恢复", "molRedoEditDrop"]].forEach(function (spec) {
    const btn = $(spec[0]);
    if (!btn) return;
    const disabled = !!viewReason || !spec[1];
    btn.disabled = disabled;
    btn.title = tx(viewReason ? viewReason : spec[2]);
    btn.setAttribute("aria-label", btn.title);
    // 同步下拉三角按钮的 disabled 状态
    const caretId = spec[3];
    if (caretId) {
      const caret = $(caretId);
      if (caret) { caret.disabled = disabled; caret.title = btn.title; }
    }
  });
}
function molAtomHistoryStack() {
  if (!MC.atomHistory || !Array.isArray(MC.atomHistory.undo) || !Array.isArray(MC.atomHistory.redo))
    MC.atomHistory = { undo: [], redo: [] };
  return MC.atomHistory;
}
function molPushAtomHistory(entry) {
  if (MC.historySuspend || !entry) return;
  const h = molAtomHistoryStack();
  h.undo.push(entry);
  h.redo.length = 0;
  molSyncAtomEditButtons();
}
// 坐标变换：记录选中原子变换前后的笛卡尔坐标，供撤销/恢复逐步还原。
function molAtomCoordSnapshots() {
  return (MC.selectedAtoms || []).map(function (sel) {
    const a = molCurrentAtom(sel);
    if (!a) return null;
    const k = molSelKey(sel.model, sel.index);
    return { model: sel.model, index: sel.index,
             before: MC.atomEdits[k] ? Object.assign({}, MC.atomEdits[k]) : null };
  }).filter(Boolean);
}
function molPushTransformHistory(snapshots) {
  // 2026-12-04: transform（移动/旋转）不再进撤销栈，
  // 只记录在 *_mcta.json 存档里（molApplyArchive 恢复）。
  // 撤销/恢复仅针对 add / delete / element change 这类结构编辑。
  // if (!snapshots || !snapshots.length) return;
  // const atoms = [];
  // snapshots.forEach(function (s) {
  //   const k = molSelKey(s.model, s.index);
  //   const after = MC.atomEdits[k] ? Object.assign({}, MC.atomEdits[k]) : null;
  //   if (JSON.stringify(s.before) === JSON.stringify(after)) return;
  //   atoms.push({ model: s.model, index: s.index, before: s.before, after: after });
  // });
  // if (atoms.length) molPushAtomHistory({ type: "transform", atoms: atoms });
}
function molAtomDeleteSnapshot(sel) {
  if (!sel) return null;
  const k = molSelKey(sel.model, sel.index);
  const a = molCurrentAtom(sel);
  if (!a) return null;
  return {
    model: sel.model, index: sel.index,
    elem: String(a.elem || a.atom || ""),
    edit: MC.atomEdits[k] ? Object.assign({}, MC.atomEdits[k]) : null,
    change: MC.atomElementChanges[k] || null,
    fixed: MC.atomFixed[k] ? Object.assign({}, MC.atomFixed[k]) : null
  };
}
function molSetAtomElementRaw(sel, sym, change) {
  const a = molCurrentAtom(sel);
  if (!a) return false;
  const k = molSelKey(sel.model, sel.index);
  if (MC.atomDeleted[k]) return false;
  molClearSelectionShapes();
  a.elem = sym;
  if (a.element !== undefined) a.element = sym;
  if (MC.viewer) {
    try {
      MC.viewer.addStyle(molSelectorAllFrames(a), {
        sphere: { color: molDefaultColor(sym), radius: molDefaultRadius(sym) }
      });
      MC.viewer.addStyle({}, {});
    } catch (err) { /* 忽略 */ }
  }
  delete MC.atomStyles[k];
  delete MC.selectStyles[k];
  if (change === undefined || change === null) delete MC.atomElementChanges[k];
  else MC.atomElementChanges[k] = change;
  molRedrawSelection();
  molFillAtomPanel(true);
  if (MC.viewer) MC.viewer.render();
  molMarkViewDirty();
  return true;
}
function molApplyAtomHistoryEntry(entry, undo) {
  if (!entry || !Array.isArray(entry.atoms)) return false;
  if (entry.type === "add") {
    let ok = false;
    if (undo) {
      entry.atoms.slice().sort(function (a, b) { return b.index - a.index; }).forEach(function (item) {
        if (molRemoveAddedAtom(item.index)) ok = true;
      });
    } else {
      entry.atoms.forEach(function (item) {
        if (molAddAtomToModel(item.elem, [item.fx, item.fy, item.fz], true)) ok = true;
      });
    }
    return ok;
  }
  if (entry.type === "delete") {
    const keys = entry.atoms.map(function (item) { return molSelKey(item.model, item.index); });
    if (undo) {
      const restored = [];
      entry.atoms.forEach(function (item) {
        const k = molSelKey(item.model, item.index);
        delete MC.atomDeleted[k];
        if (item.edit) MC.atomEdits[k] = Object.assign({}, item.edit);
        if (item.change) MC.atomElementChanges[k] = item.change;
        if (item.fixed) MC.atomFixed[k] = Object.assign({}, item.fixed);
        else delete MC.atomFixed[k];
        const atom = molCurrentAtom({ model: item.model, index: item.index });
        if (atom) molShowAtom(atom);
        restored.push({ model: item.model, index: item.index, elem: item.elem });
      });
      // 同步 edit 坐标到 3Dmol 原子对象
      molApplyAtomEdits();
      molApplyHiddenAtoms();
      // 全面重建键的渲染样式（radius/color/dashedBondConfig），
      // 确保之前 setStyle/hideStyle 替换丢掉的 stick 属性全部恢复。
      molApplyBondStyles();
      if (restored.length) {
        // 恢复的原子立刻在 3D 中重新显示并保持高亮，但不再弹出“原子坐标”窗口。
        MC.selectedAtoms = restored.slice();
        molRedrawSelection();
        // 只有坐标弹窗本来就开着时才同步其内容；不主动新建弹窗。
        molFillAtomPanel(true);
        molSyncPanelFixControls(MC.atomPanel && MC.atomPanel.panel);
        molDrawFixedLabels();
      }
      if (MC.viewer) MC.viewer.render();
      molMarkViewDirty();
      return true;
    }
    entry.atoms.forEach(function (item) {
      const k = molSelKey(item.model, item.index);
      MC.atomDeleted[k] = true;
      delete MC.atomEdits[k];
      delete MC.atomElementChanges[k];
      molCloseAtomPanel({ model: item.model, index: item.index });
    });
    MC.selectedAtoms = (MC.selectedAtoms || []).filter(function (sel) {
      return keys.indexOf(molSelKey(sel.model, sel.index)) < 0;
    });
    molClearSelectionShapes();
    molApplyHiddenAtoms();
    if (MC.viewer) MC.viewer.render();
    molFillAtomPanel(true);
    molDrawFixedLabels();
    molMarkViewDirty();
    return true;
  }
  if (entry.type === "transform") {
    let ok = false;
    entry.atoms.forEach(function (item) {
      const k = molSelKey(item.model, item.index);
      const target = undo ? item.before : item.after;
      if (target && typeof target === "object") MC.atomEdits[k] = Object.assign({}, target);
      else delete MC.atomEdits[k];
      ok = true;
    });
    if (!ok) return false;
    molRedrawSelection();
    molFillAtomPanel(true);
    if (MC.viewer) MC.viewer.render();
    molMarkViewDirty();
    return true;
  }
  if (entry.type === "element") {
    let ok = false;
    entry.atoms.forEach(function (item) {
      const sel = { model: item.model, index: item.index };
      const sym = undo ? item.from : item.to;
      const change = undo ? item.prevChange : item.to;
      if (molSetAtomElementRaw(sel, sym, change)) ok = true;
    });
    return ok;
  }
  return false;
}
function molUndoAtomEdit() {
  const reason = molAtomEditBlockReason(false);
  if (reason) { toast(reason, true); return false; }
  const h = molAtomHistoryStack();
  if (!h.undo.length) return false;
  const entry = h.undo.pop();
  MC.historySuspend = true;
  let ok = false;
  try { ok = molApplyAtomHistoryEntry(entry, true); }
  finally { MC.historySuspend = false; }
  if (ok) h.redo.push(entry);
  molSyncAtomEditButtons();
  return ok;
}
function molRedoAtomEdit() {
  const reason = molAtomEditBlockReason(false);
  if (reason) { toast(reason, true); return false; }
  const h = molAtomHistoryStack();
  if (!h.redo.length) return false;
  const entry = h.redo.pop();
  MC.historySuspend = true;
  let ok = false;
  try { ok = molApplyAtomHistoryEntry(entry, false); }
  finally { MC.historySuspend = false; }
  if (ok) h.undo.push(entry);
  molSyncAtomEditButtons();
  return ok;
}
// —— 撤销/恢复下拉历史菜单 ——
function molHistoryLabel(entry) {
  if (!entry || !entry.type) return tx("未知操作");
  const n = (entry.atoms && entry.atoms.length) || 0;
  switch (entry.type) {
    case "add":      return tx("添加原子") + (n > 1 ? " (" + n + ")" : "");
    case "delete":   return tx("删除原子") + (n > 1 ? " (" + n + ")" : "");
    case "transform":return tx("移动/旋转") + (n > 1 ? " (" + n + ")" : "");
    case "element":  return tx("修改元素") + (n > 1 ? " (" + n + ")" : "");
    default:         return tx("操作");
  }
}
function molCloseHistoryPopup() {
  const old = $("molHistoryPopup");
  if (old) old.remove();
  document.removeEventListener("mousedown", molHistoryPopupOutside);
  document.removeEventListener("keydown", molHistoryPopupEsc);
  molHistoryPopupActive = null;
}
let molHistoryPopupActive = null;
function molHistoryPopupOutside(ev) {
  const p = $("molHistoryPopup");
  if (p && !p.contains(ev.target)) molCloseHistoryPopup();
}
function molHistoryPopupEsc(ev) {
  if (ev.key === "Escape") molCloseHistoryPopup();
}
function molShowHistoryPopup(kind, anchorId) {
  // kind: "undo" 或 "redo"
  if (molHistoryPopupActive === kind) { molCloseHistoryPopup(); return; }
  molCloseHistoryPopup();
  const h = molAtomHistoryStack();
  const list = kind === "undo" ? h.undo.slice() : h.redo.slice();
  if (!list.length) return;
  // undo 栈顶是最近一次；redo 栈顶是"下一次要重做的"。
  // 下拉列表从上到下按时间倒序（最近的在最上面），点第 k 项 = 执行 k 次。
  if (kind === "redo") list.reverse();
  const popup = document.createElement("div");
  popup.id = "molHistoryPopup";
  popup.className = "mol-history-popup";
  const heading = document.createElement("div");
  heading.className = "mol-history-heading";
  heading.textContent = tx(kind === "undo" ? "撤销以下操作" : "恢复以下操作");
  popup.appendChild(heading);
  list.forEach(function (entry, idx) {
    const item = document.createElement("div");
    item.className = "mol-history-item";
    item.textContent = molHistoryLabel(entry);
    item.dataset.index = String(idx + 1);
    item.dataset.kind = kind;
    item.onmouseenter = function () {
      // 高亮到当前悬停项为止的所有项（预览效果）
      const items = popup.querySelectorAll(".mol-history-item");
      for (let i = 0; i < items.length; i++) {
        items[i].classList.toggle("mol-history-preview", i <= idx);
      }
    };
    item.onclick = function (ev) {
      ev.stopPropagation();
      const count = idx + 1;
      molCloseHistoryPopup();
      if (kind === "undo") molUndoHistorySteps(count);
      else molRedoHistorySteps(count);
    };
    popup.appendChild(item);
  });
  document.body.appendChild(popup);
  // 定位到锚点按钮正下方
  const anchor = $(anchorId);
  if (anchor) {
    const r = anchor.getBoundingClientRect();
    popup.style.top = (r.bottom + window.scrollY + 4) + "px";
    popup.style.left = (r.left + window.scrollX - 2) + "px";
    // 限制不超出视口右边
    const pw = popup.offsetWidth;
    if (r.left + pw > window.innerWidth - 8) {
      popup.style.left = Math.max(8, (window.innerWidth - pw - 8)) + "px";
    }
  }
  molHistoryPopupActive = kind;
  document.addEventListener("mousedown", molHistoryPopupOutside);
  document.addEventListener("keydown", molHistoryPopupEsc);
}
function molUndoHistorySteps(n) {
  if (!n || n <= 0) return false;
  let ok = false;
  for (let i = 0; i < n; i++) {
    if (!molUndoAtomEdit()) break;
    ok = true;
  }
  return ok;
}
function molRedoHistorySteps(n) {
  if (!n || n <= 0) return false;
  let ok = false;
  for (let i = 0; i < n; i++) {
    if (!molRedoAtomEdit()) break;
    ok = true;
  }
  return ok;
}
function molSelKey(model, index) {
  // 源帧原子与 3Dmol viewer 原子的主 model 都可能不带 model 字段（undefined）。
  // 它们存 atomEdits/atomDeleted 时统一用 model 0，这里归一以免查表落空。
  if (model === undefined || model === null) model = 0;
  return String(model) + ":" + String(index);
}
function molAtomVisible(a) { return !!a && !MC.atomDeleted[molSelKey(a.model, a.index)]; }
// 多帧模型下 selectedAtoms() 应返回当前帧，但旧版 3Dmol/自定义模型未必可靠；
// 统一保留从 model.atoms（setFrame 会切换它）直接取当前帧的兜底路径。
function molModelAtoms(model) {
  const models = molViewerModels();
  for (let i = 0; i < models.length; i++) {
    const m = models[i];
    const id = m.getID ? m.getID() : m.id;
    if (model !== undefined && id !== model && String(id) !== String(model)) continue;
    if (m.frames && m.frames.length && m.frames[MC.index || 0]) return m.frames[MC.index || 0];
    return m.atoms || [];
  }
  return [];
}
function molCurrentAtom(sel) {
  if (!MC.viewer || !sel) return null;
  try {
    if (MC.viewer.selectedAtoms) {
      const spec = { index: sel.index };
      if (sel.model !== undefined) spec.model = sel.model;
      const hits = MC.viewer.selectedAtoms(spec);
      if (hits && hits.length) return hits[0];
    }
  } catch (err) { /* 走模型兜底 */ }
  const atoms = molModelAtoms(sel.model);
  for (let i = 0; i < atoms.length; i++) if (atoms[i].index === sel.index) return atoms[i];
  return null;
}
function molAllCurrentAtoms() {
  if (MC.viewer && MC.viewer.selectedAtoms) {
    try {
      const hits = MC.viewer.selectedAtoms({}) || [];
      if (hits.length) return hits;
    } catch (err) { /* 走模型兜底 */ }
  }
  return molModelAtoms(undefined);
}
function molAtomDisplayPos(a) {
  const edit = MC.atomEdits[molSelKey(a.model, a.index)];
  return edit ? { x: edit.x, y: edit.y, z: edit.z } : { x: a.x, y: a.y, z: a.z };
}
function molCellInverse(m) {
  if (!m || m.length < 3) return null;
  const d = m[0][0]*(m[1][1]*m[2][2]-m[1][2]*m[2][1])
          - m[0][1]*(m[1][0]*m[2][2]-m[1][2]*m[2][0])
          + m[0][2]*(m[1][0]*m[2][1]-m[1][1]*m[2][0]);
  if (Math.abs(d) < 1e-12) return null;
  const a=m[0][0],b=m[0][1],c=m[0][2],e=m[1][0],f=m[1][1],g=m[1][2],h=m[2][0],i=m[2][1],j=m[2][2];
  return [[(f*j-g*i)/d,(c*i-b*j)/d,(b*g-c*f)/d],
          [(g*h-e*j)/d,(a*j-c*h)/d,(c*e-a*g)/d],
          [(e*i-f*h)/d,(b*h-a*i)/d,(a*f-b*e)/d]];
}
function molCellOffset() {
  const o = MC.cellOrigin;
  if (!o || !isFinite(o.x) || !isFinite(o.y) || !isFinite(o.z)) return { x: 0, y: 0, z: 0 };
  return o;
}
function molCartToFrac(p, cell) {
  const inv = molCellInverse(cell);
  if (!inv) return null;
  const o = molCellOffset();
  const dx = p.x - o.x, dy = p.y - o.y, dz = p.z - o.z;
  return [0,1,2].map(function (k) { return inv[0][k]*dx + inv[1][k]*dy + inv[2][k]*dz; });
}
function molFracToCart(f, cell) {
  const o = molCellOffset();
  return { x: o.x + f[0]*cell[0][0]+f[1]*cell[1][0]+f[2]*cell[2][0],
           y: o.y + f[0]*cell[0][1]+f[1]*cell[1][1]+f[2]*cell[2][1],
           z: o.z + f[0]*cell[0][2]+f[1]*cell[1][2]+f[2]*cell[2][2] };
}
function molSyncSelectButton() {
  const b = $("molSelectAtoms");
  if (!b) return;
  b.classList.toggle("active", !!MC.selectMode);
  b.setAttribute("aria-pressed", MC.selectMode ? "true" : "false");
  const label = MC.selectMode ? "取消选中原子"
    : "选中原子（Shift+框选 / Ctrl+点击；按钮模式弹坐标，未进入时只高亮；Shift+方向键旋转原子，Shift+Alt+方向键移动原子）";
  b.title = tx(label);
  b.setAttribute("aria-label", b.title);
}
function molAtomStyleSnapshot(a) {
  const sph = (a && a.style && a.style.sphere) || {};
  return {
    color: sph.color || molDefaultColor(a && a.elem),
    radius: typeof sph.radius === "number" ? sph.radius : molDefaultRadius(a && a.elem)
  };
}
function molRestoreSelectionStyles() {
  if (!MC.viewer || !MC.selectStyles) { MC.selectStyles = {}; return; }
  // molSelKey 里的 model 来自 3Dmol 原子：画布点选时可能是 undefined 或对象，
  // String(model) 得到 "undefined"/"[object Object]"，Number() 变 NaN，
  // molCurrentAtom({model:NaN,...}) 找不到原子 → 取消选中后黄色放大样式残留、
  // 反复选中还会把放大半径当基准越叠越大。改为按 index 在当前显示原子中定位。
  const atoms = molAllCurrentAtoms() || [];
  Object.keys(MC.selectStyles).forEach(function (k) {
    const parts = k.split(":");
    const idx = Number(parts[parts.length - 1]);
    let a = null;
    for (let i = 0; i < atoms.length; i++) {
      if (atoms[i].index === idx) { a = atoms[i]; break; }
    }
    const orig = MC.selectStyles[k];
    if (a && orig) {
      try { MC.viewer.addStyle(molSelector(a), { sphere: { color: orig.color, radius: orig.radius } }); }
      catch (err) { /* 忽略 */ }
    }
  });
  MC.selectStyles = {};
}
function molClearSelectionShapes() {
  // 先恢复上一次选中原子的原生样式，再清掉标记形状。
  molRestoreSelectionStyles();
  if (!MC.viewer) { MC.selectShapes = []; return; }
  (MC.selectShapes || []).forEach(function (sh) {
    try { MC.viewer.removeShape(sh); } catch (err) { /* 忽略 */ }
  });
  MC.selectShapes = [];
}
function molHideAtom(a) {
  if (!MC.viewer || !a) return;
  try {
    MC.viewer.addStyle(molSelector(a),
      { sphere: { hidden: true }, stick: { hidden: true }, line: { hidden: true } });
  } catch (err) { /* 忽略 */ }
}
// 删除原子用 addStyle 把它隐藏了；撤销恢复时必须显式取消隐藏，
// 否则状态里原子已回来，3D 中却仍然看不见。
// 用 addStyle（merge）而非 setStyle（replace），避免把 stick 对象的
// radius / color / dashedBondConfig 等属性一起清掉。
function molShowAtom(a) {
  if (!MC.viewer || !a) return;
  const k = molAtomKey(a);
  const st = MC.atomStyles[k] || molAtomStyleSnapshot(a);
  try {
    MC.viewer.addStyle(molSelectorAllFrames(a), {
      sphere: { color: st.color, radius: st.radius, hidden: !molAtomsVisible },
      stick: { hidden: !molBondsVisible },
      line: { hidden: !molBondsVisible }
    });
  } catch (err) { /* 忽略 */ }
}
function molApplyHiddenAtoms() {
  if (!MC.viewer) return;
  molAllCurrentAtoms().forEach(function (a) {
    if (!molAtomVisible(a)) molHideAtom(a);
  });
}
// 把编辑后的坐标直接写回 3Dmol 原子对象；setStyle/addStyle 会清空 molObj，
// 之后 render 会按新坐标重建球和键，因此浮窗能实时看到结构变化。
function molApplyAtomEdits() {
  if (!MC.viewer) return;
  Object.keys(MC.atomEdits || {}).forEach(function (k) {
    if (MC.atomDeleted[k]) return;
    const parts = k.split(":");
    const a = molCurrentAtom({ model: Number(parts[0]), index: Number(parts[1]) });
    if (!a) return;
    const p = MC.atomEdits[k];
    a.x = p.x; a.y = p.y; a.z = p.z;
  });
}
function molChangeAtomElement(sel, text, record, noHistory) {
  if (!sel) return false;
  const reason = molAtomEditBlockReason(false);
  if (reason) { toast(reason, true); return false; }
  const sym = molResolveElement(text);
  if (!sym) { toast(tx("元素名或符号无效"), true); return false; }
  const a = molCurrentAtom(sel);
  if (!a) return false;
  const k = molSelKey(sel.model, sel.index);
  if (MC.atomDeleted[k]) return false;
  const from = String(a.elem || a.atom || "");
  const prevChange = MC.atomElementChanges[k] || null;
  if (!molSetAtomElementRaw(sel, sym, record === false ? prevChange : sym)) return false;
  if (!noHistory) molPushAtomHistory({ type: "element", atoms: [
    { model: sel.model, index: sel.index, from: from, to: sym, prevChange: prevChange }
  ] });
  return true;
}
function molAtomPanelSelections() {
  // 坐标弹窗存在时，一律按弹窗中列出的原子操作，不依赖当前高亮状态。
  const state = MC.atomPanel;
  if (state && state.items) {
    return (state.order || []).map(function (k) { return state.items[k]; })
      .filter(function (item) { return item && item.sel; })
      .map(function (item) { return item.sel; });
  }
  return (MC.selectedAtoms || []).slice();
}
function molChangeSelectedElement(text) {
  // 直接按弹窗中列出的原子修改，不要求它们仍处于选中状态。
  const list = molAtomPanelSelections();
  if (!list.length) { toast(tx("请先选择原子"), true); return false; }
  const entries = [];
  const to = molResolveElement(text);
  MC.historySuspend = true;
  try {
    list.forEach(function (sel) {
      const a = molCurrentAtom(sel);
      if (!a) return;
      const k = molSelKey(sel.model, sel.index);
      const from = String(a.elem || a.atom || "");
      const prevChange = MC.atomElementChanges[k] || null;
      if (molChangeAtomElement(sel, text, true, true)) {
        entries.push({ model: sel.model, index: sel.index, from: from,
                       to: to || text, prevChange: prevChange });
      }
    });
  } finally { MC.historySuspend = false; }
  if (entries.length) molPushAtomHistory({ type: "element", atoms: entries });
  return entries.length > 0;
}
function molRedrawSelection() {
  molClearSelectionShapes();
  if (!MC.viewer) return;
  const baseStyles = {};
  (MC.selectedAtoms || []).forEach(function (sel) {
    if (MC.atomDeleted[molSelKey(sel.model, sel.index)]) return;
    const a = molCurrentAtom(sel);
    if (!a) return;
    const k = molSelKey(sel.model, sel.index);
    baseStyles[k] = MC.selectStyles[k] || molAtomStyleSnapshot(a);
    MC.selectStyles[k] = baseStyles[k];
  });
  // 先把编辑后的坐标写回原子，再隐藏删除项；随后用空 addStyle 强制重建几何。
  molApplyAtomEdits();
  molApplyHiddenAtoms();
  if (Object.keys(MC.atomEdits || {}).length) MC.viewer.addStyle({}, {});
  (MC.selectedAtoms || []).forEach(function (sel) {
    if (MC.atomDeleted[molSelKey(sel.model, sel.index)]) return;
    const a = molCurrentAtom(sel);
    if (!a) return;
    const k = molSelKey(sel.model, sel.index);
    const orig = baseStyles[k] || molAtomStyleSnapshot(a);
    try {
      MC.viewer.addStyle(molSelector(a), { sphere: {
        color: "#ffcc00", radius: Math.max(0.38, orig.radius * 1.3)
      }});
    } catch (err) { /* 忽略 */ }
  });
  MC.viewer.render();
  molDrawFixedLabels();
}
function molAtomPanelKey(sel) { return molSelKey(sel && sel.model, sel && sel.index); }
// 只有一个“原子坐标”弹窗：所有选中原子按行放在其中。
// 弹窗本身只在显式关闭（关闭按钮 / Esc / 退出选择模式）时移除；
// 单个原子被取消选中或删除时只移除对应行。
function molHideAtomPanel() {
  const state = MC.atomPanel;
  if (state) {
    if (state.boundsObserver) { try { state.boundsObserver.disconnect(); } catch (err) {} state.boundsObserver = null; }
    if (state.onBoundsResize) { window.removeEventListener("resize", state.onBoundsResize); state.onBoundsResize = null; }
    if (state.panel && state.panel.parentNode) state.panel.parentNode.removeChild(state.panel);
  }
  MC.atomPanel = null;
  MC.atomPanelSel = null;
}
function molCloseAtomPanel(sel) {
  // 不传 sel 表示关闭整个弹窗。
  if (!sel) { molHideAtomPanel(); return; }
  const state = MC.atomPanel;
  if (!state || !state.items) return;
  const key = molAtomPanelKey(sel);
  const item = state.items[key];
  if (!item) return;
  if (item.row && item.row.parentNode) item.row.parentNode.removeChild(item.row);
  delete state.items[key];
  state.order = (state.order || []).filter(function (k) { return k !== key; });
  // Keep the panel even when no rows remain; close it only via close icon / Esc / closeStructure.
  if (!state.order.length) { MC.atomPanelSel = null; return; }
  if (MC.atomPanelSel && molAtomPanelKey(MC.atomPanelSel) === key) {
    const last = state.order[state.order.length - 1];
    MC.atomPanelSel = state.items[last] ? state.items[last].sel : null;
  }
}
function molHideAddPanel() {
  const panel = $("molAddPanel");
  if (panel) panel.classList.add("hidden");
  molHidePeriodicPanel();
}
let molPeriodicTarget = null;
function molHidePeriodicPanel() {
  const panel = $("molPeriodicPanel");
  if (panel) panel.classList.add("hidden");
}
function molOpenPeriodicPanel(ev, target) {
  const add = $("molAddPanel");
  if ((!add || add.classList.contains("hidden")) && !(MC.atomPanel && MC.atomPanel.panel)) return;
  molPeriodicTarget = target || $("molAddElem");
  molBuildPeriodicTable();
  const panel = $("molPeriodicPanel");
  if (!panel) return;
  panel.classList.remove("hidden");
  // 从坐标弹窗打开时，周期表必须盖在坐标弹窗之上。
  if (MC.atomPanel && MC.atomPanel.panel) {
    const atomZ = parseInt(MC.atomPanel.panel.style.zIndex, 10) || 30;
    panel.style.zIndex = String(Math.max(30, atomZ + 10));
  } else {
    panel.style.zIndex = "";
  }
  molPositionPickPanel(ev, panel);
}
function molBuildPeriodicTable() {
  const box = $("molAddTable");
  if (!box || box.childElementCount) return;
  MOL_PERIODIC_ROWS.forEach(function (row) {
    for (let col = 0; col < 18; col++) {
      const sym = row[col] || "";
      if (!sym) {
        const blank = document.createElement("span");
        blank.className = "mol-add-cell blank";
        box.appendChild(blank);
        continue;
      }
      const info = molElementInfo(sym) || [sym, "", ""];
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "mol-add-cell";
      btn.textContent = sym;
      btn.title = info[1] ? info[1] + " / " + info[2] : sym;
      btn.onclick = function (ev) {
        ev.stopPropagation();
        const input = molPeriodicTarget || $("molAddElem");
        if (input && document.contains(input)) input.value = sym;
        molHidePeriodicPanel();
      };
      box.appendChild(btn);
    }
  });
}
function molOpenAddPanel(ev) {
  const reason = molAtomEditBlockReason(true);
  if (reason) { toast(reason, true); return; }
  molCancelPendingAdd();
  if (!MC.cell) { toast(tx("需要晶格信息才能按分数坐标新增原子"), true); return; }
  molBuildPeriodicTable();
  molHidePeriodicPanel();
  const panel = $("molAddPanel");
  if (!panel) return;
  panel.classList.remove("hidden");
  molPositionPickPanel(ev, panel);
  const input = $("molAddElem");
  if (input) input.focus();
}
function molSubmitAddAtom() {
  const reason = molAtomEditBlockReason(true);
  if (reason) { toast(reason, true); return false; }
  if (!MC.cell) { toast(tx("需要晶格信息才能按分数坐标新增原子"), true); return false; }
  const input = $("molAddElem");
  const sym = input ? molResolveElement(input.value) : null;
  if (!sym) { toast(tx("元素名或符号无效"), true); return false; }
  const frac = ["Fx", "Fy", "Fz"].map(function (axis) {
    const el = $("molAdd" + axis);
    return el ? Number(el.value) || 0 : 0;
  });
  if (!molAddAtomToModel(sym, frac, true)) { toast(tx("新增原子失败"), true); return false; }
  toast(tx("已新增原子") + " " + sym, false, $("molAddAtom"));
  molHideAddPanel();
  return true;
}
function molAtomInput(row, prefix, axis) {
  return row && row.querySelector('[data-atom-axis="' + prefix + axis + '"]');
}
function molPanelNums(row, prefix) {
  return ["x", "y", "z"].map(function (axis) {
    const el = molAtomInput(row, prefix, axis);
    return el ? Number(el.value) || 0 : 0;
  });
}
function molSetAtomPanelSource(item, prefix) {
  const next = prefix === "F" ? "frac" : "cart";
  if (item.source === next) return;
  item.source = next;
  molFillAtomPanel(false, item);
}
function molSetPanelNums(row, prefix, vals, force) {
  ["x", "y", "z"].forEach(function (axis, i) {
    const el = molAtomInput(row, prefix, axis);
    if (el && (force || document.activeElement !== el)) el.value = Number(vals[i]).toFixed(4);
  });
}
function molFillAtomPanel(force, only) {
  const state = MC.atomPanel;
  if (!state || !state.panel) return;
  const panel = state.panel;
  const items = only
    ? [only]
    : (state.order || []).map(function (k) { return state.items[k]; }).filter(Boolean);
  const viewOnly = !!molAtomEditBlockReason(false);
  panel.classList.toggle("mol-atom-viewonly", viewOnly);
  items.forEach(function (item) {
    if (!item || !item.row) return;
    const row = item.row, sel = item.sel;
    const a = molCurrentAtom(sel);
    // 模型重建/切帧瞬间可能取不到原子；保留该行，等下一次刷新即可。
    if (!a) {
      const meta0 = row.querySelector(".mol-atom-meta");
      if (meta0) meta0.textContent = "#" + sel.index + "  " + String(sel.elem || "") + "  ·  暂不可用";
      return;
    }
    const p = molAtomDisplayPos(a);
    const many = MC.frames > 1;
    const frac = MC.cell ? molCartToFrac(p, MC.cell) : null;
    const elem = String(a.elem || a.atom || "");
    const meta = row.querySelector(".mol-atom-meta");
    const modeLabel = MC.volume ? "  ·  等值面" : (many ? "  ·  多帧轨迹" : "");
    if (meta) meta.textContent = "#" + sel.index + "  " + elem + modeLabel;
    ["Fx", "Fy", "Fz"].forEach(function (axis, i) {
      const el = molAtomInput(row, "F", axis.slice(1));
      if (!el) return;
      // 分数与笛卡尔坐标互斥编辑；等值面/轨迹下只读，仅用于查看坐标。
      el.readOnly = viewOnly || !frac || item.source !== "frac";
      if (!frac) el.value = "";
      else if (force || document.activeElement !== el) el.value = Number(frac[i]).toFixed(4);
    });
    molSetPanelNums(row, "C", [p.x, p.y, p.z], force);
    ["Cx", "Cy", "Cz"].forEach(function (axis) {
      const el = molAtomInput(row, "C", axis.slice(1));
      if (el) el.readOnly = viewOnly || item.source !== "cart";
    });
    const del = row.querySelector(".mol-atom-del");
    if (del) {
      del.disabled = viewOnly;
      del.classList.toggle("hidden", viewOnly);
      del.title = tx(viewOnly ? "当前模式不可删除原子" : "删除原子");
    }
  });
  molSyncPanelFixControls(panel);
  molClampAtomPanel(panel);
}
function molAtomPanelArea(panel) {
  const win = (panel && panel.closest && panel.closest(".mol-win")) ||
    ($("molView") && $("molView").querySelector(".mol-win"));
  if (!win) return null;
  const canvas = win.querySelector(".mol-canvas") || win;
  const wr = win.getBoundingClientRect();
  const cr = canvas.getBoundingClientRect();
  return { left: cr.left - wr.left, top: cr.top - wr.top,
           right: cr.right - wr.left, bottom: cr.bottom - wr.top,
           width: cr.width, height: cr.height,
           clientLeft: wr.left, clientTop: wr.top };
}
// 把弹窗限制在结构显示区内（不覆盖浮窗标题栏/工具栏），并在空间不足时让内容区滚动。
function molClampAtomPanel(panel) {
  if (!panel) return;
  const area = molAtomPanelArea(panel);
  if (!area) return;
  const margin = 6;
  const maxW = Math.max(80, area.width - margin * 2);
  const maxH = Math.max(60, area.height - margin * 2);
  panel.style.maxWidth = maxW + "px";
  panel.style.maxHeight = maxH + "px";
  const w = panel.offsetWidth || 320;
  const h = panel.offsetHeight || 220;
  const minLeft = area.left + margin;
  const minTop = area.top + margin;
  const maxLeft = Math.max(minLeft, area.right - margin - w);
  const maxTop = Math.max(minTop, area.bottom - margin - h);
  let left = parseFloat(panel.style.left);
  let top = parseFloat(panel.style.top);
  if (!Number.isFinite(left)) left = area.left + (area.width - w) / 2;
  if (!Number.isFinite(top)) top = area.top + (area.height - h) / 2;
  panel.style.left = Math.max(minLeft, Math.min(left, maxLeft)) + "px";
  panel.style.top = Math.max(minTop, Math.min(top, maxTop)) + "px";
}
// 浮窗/显示区变化后，若弹窗已不完整落在结构显示区内，则复位到右上角。
function molAtomPanelNeedsReposition(panel) {
  const area = molAtomPanelArea(panel);
  if (!area) return false;
  const margin = 6;
  const w = panel.offsetWidth || 320;
  const h = panel.offsetHeight || 220;
  const left = parseFloat(panel.style.left);
  const top = parseFloat(panel.style.top);
  if (!Number.isFinite(left) || !Number.isFinite(top)) return true;
  const minLeft = area.left + margin;
  const minTop = area.top + margin;
  const maxLeft = Math.max(minLeft, area.right - margin - w);
  const maxTop = Math.max(minTop, area.bottom - margin - h);
  return left < minLeft - 0.5 || left > maxLeft + 0.5 ||
         top < minTop - 0.5 || top > maxTop + 0.5;
}
// 弹窗是否压在结构（可见原子/晶格）的屏幕投影范围上。结构点取自与取景同一份
// molFitPoints()，投影到画布坐标后加上画布相对浮窗的偏移，与弹窗矩形求交。
function molAtomPanelOverlapsStructure(panel) {
  const v = (typeof MC !== "undefined") && MC.viewer;
  const area = molAtomPanelArea(panel);
  if (!v || !area || typeof v.modelToScreen !== "function") return false;
  const host = $("molCanvas");
  if (!host) return false;
  const pts = typeof molFitPoints === "function" ? molFitPoints() : [];
  if (!pts || !pts.length) return false;
  const off = molFitCanvasOffset(v, host);
  const scr = molBatchScreen(v, pts, off);
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
  scr.forEach(function (p) {
    if (!p) return;
    minX = Math.min(minX, p.x); maxX = Math.max(maxX, p.x);
    minY = Math.min(minY, p.y); maxY = Math.max(maxY, p.y);
  });
  if (!isFinite(minX) || !isFinite(minY)) return false;
  const sLeft = minX + area.left, sRight = maxX + area.left;
  const sTop = minY + area.top, sBottom = maxY + area.top;
  const left = parseFloat(panel.style.left), top = parseFloat(panel.style.top);
  if (!Number.isFinite(left) || !Number.isFinite(top)) return false;
  const w = panel.offsetWidth || 320, h = panel.offsetHeight || 220;
  const overlapX = Math.min(left + w, sRight) - Math.max(left, sLeft);
  const overlapY = Math.min(top + h, sBottom) - Math.max(top, sTop);
  return overlapX > 2 && overlapY > 2;
}
function molWatchAtomPanelBounds(state, panel) {
  const win = panel && panel.closest && panel.closest(".mol-win");
  const canvas = win && win.querySelector(".mol-canvas");
  state.onBoundsResize = function () {
    if (state.panel !== panel || !panel.parentNode) return;
    // 浮窗尺寸变化后：越界或压在晶格/原子上方时，贴回右上角。
    if (molAtomPanelNeedsReposition(panel) || molAtomPanelOverlapsStructure(panel)) {
      molPositionAtomPanel(null, panel);
    } else {
      molClampAtomPanel(panel);
    }
  };
  window.addEventListener("resize", state.onBoundsResize);
  if (typeof ResizeObserver !== "undefined" && canvas) {
    state.boundsObserver = new ResizeObserver(state.onBoundsResize);
    state.boundsObserver.observe(canvas);
    state.boundsObserver.observe(panel);
  }
}
// 右上角工具栏（密度切换/帧播放）的可见高度：隐藏项不计入，闲置淡出时仍占位。
// 原子坐标弹窗默认在右上，需要按这段高度下移，避免遮挡顶栏按钮。
function molTopbarOffset() {
  const host = $("molCanvas");
  const topbar = host && host.querySelector(".mol-topbar");
  if (!topbar) return 0;
  const h = topbar.getBoundingClientRect().height;
  return h > 0 ? Math.ceil(h) + 8 : 0;  // 顶栏 top 6px，再留约 8px 间距
}
function molPositionAtomPanel(ev, panel) {
  const area = molAtomPanelArea(panel);
  if (!area) return;
  // 先按当前可用空间收紧最大尺寸，再贴紧右上角，避免缩放后尺寸变化导致偏左。
  molClampAtomPanel(panel);
  // 默认贴紧结构显示区右上角，不跟随右键/点击位置；顶栏可见时整体下移。
  panel.style.left = (area.right - 6 - (panel.offsetWidth || 320)) + "px";
  panel.style.top = (area.top + 6 + molTopbarOffset()) + "px";
  molClampAtomPanel(panel);
}
function molBindAtomPanelDrag(panel) {
  const head = panel.querySelector(".mol-pick-head");
  if (!head) return;
  let drag = null;
  head.addEventListener("pointerdown", function (ev) {
    if (ev.button !== 0 || (ev.target && ev.target.closest && ev.target.closest("button, input, select, textarea"))) return;
    ev.preventDefault(); ev.stopPropagation();
    drag = { x: ev.clientX, y: ev.clientY,
             left: parseFloat(panel.style.left) || 0, top: parseFloat(panel.style.top) || 0 };
    panel.style.zIndex = String(++MC.atomPanelZ);
    try { head.setPointerCapture(ev.pointerId); } catch (err) {}
  });
  head.addEventListener("pointermove", function (ev) {
    if (!drag) return;
    ev.preventDefault(); ev.stopPropagation();
    panel.style.left = (drag.left + ev.clientX - drag.x) + "px";
    panel.style.top = (drag.top + ev.clientY - drag.y) + "px";
    molClampAtomPanel(panel);
  });
  ["pointerup", "pointercancel"].forEach(function (name) {
    head.addEventListener(name, function () { drag = null; });
  });
  head.addEventListener("click", function (ev) { ev.stopPropagation(); });
}
// 坐标弹窗“固定”选择框：All / x / y / z 作用于弹窗中列出的所有原子。
// All 表示三个方向都固定；x/y/z 可单独勾选组合。三者全关即取消固定。
function molSyncPanelFixControls(panel) {
  if (!panel) return;
  const list = molAtomPanelSelections();
  function stateFor(key) {
    let all = list.length > 0, any = false;
    list.forEach(function (sel) {
      const f = MC.atomFixed[molAtomPanelKey(sel)] || {};
      const on = key === "all" ? !!(f.x && f.y && f.z) : !!f[key];
      if (on) any = true; else all = false;
    });
    return { all: all, any: any };
  }
  ["all", "x", "y", "z"].forEach(function (key) {
    const box = panel.querySelector(".mol-atom-fix-" + key);
    if (!box) return;
    const s = stateFor(key);
    box.checked = s.all;
    box.indeterminate = s.any && !s.all;
  });
}
function molApplyPanelAtomFix(axis, on) {
  const list = molAtomPanelSelections();
  if (!list.length) return false;
  const targets = axis === "all" ? ["x", "y", "z"] : [axis];
  list.forEach(function (sel) {
    const k = molAtomPanelKey(sel);
    const f = MC.atomFixed[k] || { x: false, y: false, z: false };
    targets.forEach(function (name) { f[name] = !!on; });
    if (f.x || f.y || f.z) MC.atomFixed[k] = f;
    else delete MC.atomFixed[k];
  });
  // 仅有固定状态变化时也要写回 POSCAR（含全部取消固定的情形）。
  MC.fixDirty = true;
  molDrawFixedLabels();
  if (MC.viewer) MC.viewer.render();
  molSyncPanelFixControls(MC.atomPanel && MC.atomPanel.panel);
  molMarkViewDirty();
  return true;
}
// Ctrl+Shift+F：把当前选中的原子在“全固定 xyz”与“取消固定”之间切换，等价于坐标弹窗
// 里的 All 勾选框；切换后锁标记即时显示/隐藏，下次存档写回 POSCAR 的 T/F。
function molToggleSelectedFixed() {
  const list = (MC.selectedAtoms || []).filter(function (sel) {
    return sel && Number.isInteger(sel.index);
  });
  if (!list.length) return false;
  // 只要有一个选中原子未全固定就全部固定；全部已固定时则一次性取消。
  const allFixed = list.every(function (sel) {
    const f = MC.atomFixed[molAtomPanelKey(sel)];
    return !!(f && f.x && f.y && f.z);
  });
  list.forEach(function (sel) {
    const k = molAtomPanelKey(sel);
    if (allFixed) delete MC.atomFixed[k];
    else MC.atomFixed[k] = { x: true, y: true, z: true };
  });
  MC.fixDirty = true;
  molDrawFixedLabels();
  if (MC.viewer) MC.viewer.render();
  molSyncPanelFixControls(MC.atomPanel && MC.atomPanel.panel);
  molMarkViewDirty();
  return true;
}
function molBindAtomPanelChrome(panel) {
  panel.addEventListener("click", function (ev) { ev.stopPropagation(); });
  // 周期表由弹窗内的图标打开；未选元素时点击弹窗其它位置应收起周期表。
  panel.addEventListener("pointerdown", function (ev) {
    if (ev.target && ev.target.closest && ev.target.closest(".mol-add-table-btn")) return;
    const periodic = $("molPeriodicPanel");
    if (periodic && !periodic.classList.contains("hidden")) molHidePeriodicPanel();
  });
  ["all", "x", "y", "z"].forEach(function (axis) {
    const box = panel.querySelector(".mol-atom-fix-" + axis);
    if (box) box.onchange = function (ev) {
      ev.stopPropagation();
      molApplyPanelAtomFix(axis, box.checked);
    };
  });
  const elemInput = panel.querySelector(".mol-atom-elem-input");
  const elemApply = panel.querySelector(".mol-atom-elem-apply");
  if (elemApply) elemApply.onclick = function (ev) {
    ev.stopPropagation();
    if (elemInput) molChangeSelectedElement(elemInput.value);
  };
  if (elemInput) elemInput.onkeydown = function (ev) {
    if (ev.key !== "Enter") return;
    ev.preventDefault(); ev.stopPropagation();
    if (elemApply) elemApply.click();
  };
  const tableBtn = panel.querySelector(".mol-atom-elem-table");
  if (tableBtn) tableBtn.onclick = function (ev) {
    ev.stopPropagation();
    molOpenPeriodicPanel(ev, elemInput);
  };
  const delAll = panel.querySelector(".mol-atom-del-all");
  // 弹窗中的“删除所有选中原子”直接删除：可随时用撤销/恢复按钮还原，无需确认。
  if (delAll) delAll.onclick = function (ev) { ev.stopPropagation(); molDeletePanelAtomsNoConfirm(); };
  const close = panel.querySelector(".mol-atom-close");
  if (close) close.onclick = function (ev) { ev.stopPropagation(); molHideAtomPanel(); };
}
function molBindAtomRow(row, item) {
  const del = row.querySelector(".mol-atom-del");
  if (del) del.onclick = function (ev) { ev.stopPropagation(); molDeleteAtom(item.sel); };
  const elemInput = row.querySelector(".mol-atom-row-elem-input");
  const elemApply = row.querySelector(".mol-atom-row-elem-apply");
  const elemTable = row.querySelector(".mol-atom-row-elem-table");
  if (elemTable) elemTable.onclick = function (ev) {
    ev.stopPropagation();
    molOpenPeriodicPanel(ev, elemInput);
  };
  if (elemApply) elemApply.onclick = function (ev) {
    ev.stopPropagation();
    molChangeAtomElement(item.sel, elemInput && elemInput.value, true);
  };
  if (elemInput) elemInput.onkeydown = function (ev) {
    if (ev.key !== "Enter") return;
    ev.preventDefault(); ev.stopPropagation();
    if (elemApply) elemApply.click();
  };
  ["F", "C"].forEach(function (prefix) {
    ["x", "y", "z"].forEach(function (axis) {
      const el = molAtomInput(row, prefix, axis);
      if (!el) return;
      el.addEventListener("focus", function () { molSetAtomPanelSource(item, prefix); });
      el.oninput = function () {
        const sel = item.sel;
        if (!sel || molAtomEditBlockReason(false)) return;
        molSetAtomPanelSource(item, prefix);
        const a = molCurrentAtom(sel);
        if (!a) return;
        let pos = null;
        if (prefix === "F" && MC.cell) {
          const f = molPanelNums(row, "F");
          pos = molFracToCart(f, MC.cell);
          molSetPanelNums(row, "C", [pos.x, pos.y, pos.z]);
        } else if (prefix === "C") {
          const v = molPanelNums(row, "C");
          pos = { x: v[0], y: v[1], z: v[2] };
          if (MC.cell) {
            const frac = molCartToFrac(pos, MC.cell);
            if (frac) molSetPanelNums(row, "F", frac);
          }
        }
        if (!pos) return;
        MC.atomEdits[molSelKey(sel.model, sel.index)] = pos;
        molRedrawSelection();
        molMarkViewDirty();
      };
    });
  });
}
// sels 可传单个原子或数组；replace=true 时让行严格等于当前传入的原子集合。
function molOpenAtomPanel(sels, ev, replace) {
  const list = (Array.isArray(sels) ? sels : [sels]).filter(Boolean);
  if (!list.length) return;
  const template = $("molAtomPanel"), rowTemplate = $("molAtomRow");
  if (!template || !rowTemplate) return;
  // 浮窗内始终只保留一个坐标弹窗；清掉非当前状态持有的旧克隆。
  document.querySelectorAll(".mol-atom-panel:not([data-atom-template])").forEach(function (el) {
    if (MC.atomPanel && MC.atomPanel.panel === el) return;
    if (el.parentNode) el.parentNode.removeChild(el);
  });
  let state = MC.atomPanel;
  if (!state || !state.panel || !state.panel.parentNode) {
    const win = $("molView") && $("molView").querySelector(".mol-win");
    if (!win) return;
    const panel = template.cloneNode(true);
    panel.removeAttribute("id");
    panel.removeAttribute("data-atom-template");
    panel.classList.remove("hidden");
    state = { panel: panel, items: {}, order: [] };
    MC.atomPanel = state;
    win.appendChild(panel);
    panel.style.zIndex = String(++MC.atomPanelZ);
    molPositionAtomPanel(ev, panel);
    molBindAtomPanelDrag(panel);
    molBindAtomPanelChrome(panel);
    molWatchAtomPanelBounds(state, panel);
  } else {
    state.panel.style.zIndex = String(++MC.atomPanelZ);
  }
  if (replace) {
    const keep = {};
    list.forEach(function (sel) { keep[molAtomPanelKey(sel)] = true; });
    (state.order || []).slice().forEach(function (key) {
      if (keep[key]) return;
      const old = state.items[key];
      if (old && old.row && old.row.parentNode) old.row.parentNode.removeChild(old.row);
      delete state.items[key];
    });
    state.order = state.order.filter(function (key) { return !!state.items[key]; });
  }
  const rows = state.panel.querySelector(".mol-atom-rows");
  if (!rows) return;
  list.forEach(function (sel) {
    const key = molAtomPanelKey(sel);
    let item = state.items[key];
    if (!item) {
      const row = rowTemplate.cloneNode(true);
      row.removeAttribute("id");
      row.removeAttribute("data-atom-row-template");
      row.classList.remove("hidden");
      row.dataset.atomKey = key;
      item = { sel: { model: sel.model, index: sel.index, elem: sel.elem },
               source: "cart", row: row };
      state.items[key] = item;
      state.order.push(key);
      rows.appendChild(row);
      molBindAtomRow(row, item);
    } else if (sel.elem) {
      item.sel.elem = sel.elem;
    }
  });
  const last = state.items[molAtomPanelKey(list[list.length - 1])];
  MC.atomPanelSel = last ? last.sel : null;
  molFillAtomPanel(false);
  molClampAtomPanel(state.panel);
}
// opts.silent：未进入按钮模式时，快捷键选中（Shift+框选 / Ctrl+点击）只高亮，不新建“原子坐标”弹窗。
// 按钮模式内的快捷键选中照常弹坐标；已有弹窗始终保留到显式关闭，其余操作与按钮模式一致。
function molAfterSelectionChange(ev, opts) {
  molRedrawSelection();
  molSyncSelectButton();
  if ((MC.selectedAtoms || []).length && !(opts && opts.silent)) {
    // 所有选中原子共用一个弹窗；空选择时保留已有弹窗，等用户显式关闭。
    molOpenAtomPanel(MC.selectedAtoms, ev, true);
  }
  molMarkViewDirty();
}
function molSelectAtom(desc, additive, ev, opts) {
  if (!desc) return;
  const k = molSelKey(desc.model, desc.index);
  const at = MC.selectedAtoms.findIndex(function (x) { return molSelKey(x.model, x.index) === k; });
  if (additive) {
    if (at >= 0) { MC.selectedAtoms.splice(at, 1); molCloseAtomPanel(desc); }
    else MC.selectedAtoms.push(desc);
  } else {
    // 普通点击只选一个；此前选中的原子取消高亮，但坐标弹窗保留到手动关闭。
    MC.selectedAtoms = [desc];
  }
  molAfterSelectionChange(ev, opts);
}
function molDeleteAtom(sel) {
  if (!sel) return false;
  const reason = molAtomEditBlockReason(false);
  if (reason) { toast(reason, true); return false; }
  const snap = molAtomDeleteSnapshot(sel);
  if (!snap) return false;
  const k = molSelKey(sel.model, sel.index);
  MC.atomDeleted[k] = true;
  delete MC.atomEdits[k];
  delete MC.atomElementChanges[k];
  delete MC.atomFixed[k];
  MC.selectedAtoms = MC.selectedAtoms.filter(function (x) { return molSelKey(x.model, x.index) !== k; });
  molCloseAtomPanel(sel);
  molClearSelectionShapes();
  molRedrawSelection();
  molApplyHiddenAtoms();
  if (MC.viewer) MC.viewer.render();
  molDrawFixedLabels();
  molMarkViewDirty();
  molPushAtomHistory({ type: "delete", atoms: [snap] });
  return true;
}
function molDeleteSelected(victims) {
  const targets = (victims || MC.selectedAtoms || []).slice();
  if (!targets.length) return false;
  const reason = molAtomEditBlockReason(false);
  if (reason) { toast(reason, true); return false; }
  const snapshots = targets.map(molAtomDeleteSnapshot).filter(Boolean);
  const victimKeys = targets.map(function (sel) { return molSelKey(sel.model, sel.index); });
  targets.forEach(function (sel) {
    const k = molSelKey(sel.model, sel.index);
    MC.atomDeleted[k] = true;
    delete MC.atomEdits[k];
    delete MC.atomElementChanges[k];
    delete MC.atomFixed[k];
    molCloseAtomPanel(sel);
  });
  MC.selectedAtoms = (MC.selectedAtoms || []).filter(function (sel) {
    return victimKeys.indexOf(molSelKey(sel.model, sel.index)) < 0;
  });
  molClearSelectionShapes();
  molApplyHiddenAtoms();
  if (MC.viewer) MC.viewer.render();
  molDrawFixedLabels();
  molMarkViewDirty();
  if (snapshots.length) molPushAtomHistory({ type: "delete", atoms: snapshots });
  return true;
}
// 坐标弹窗内的删除按钮：不弹确认框，直接删掉弹窗中列出的所有原子。
function molDeletePanelAtomsNoConfirm() {
  const list = molAtomPanelSelections().filter(function (sel) {
    return !MC.atomDeleted[molSelKey(sel.model, sel.index)];
  });
  if (!list.length) { toast(tx("请先选择原子"), true); return false; }
  const reason = molAtomEditBlockReason(false);
  if (reason) { toast(reason, true); return false; }
  return molDeleteSelected(list);
}
async function molDeleteSelectedWithConfirm() {
  const list = molAtomPanelSelections().filter(function (sel) {
    return !MC.atomDeleted[molSelKey(sel.model, sel.index)];
  });
  if (!list.length) { toast(tx("请先选择原子"), true); return false; }
  const reason = molAtomEditBlockReason(false);
  if (reason) { toast(reason, true); return false; }
  const ok = await openConfirm(tx("删除原子"),
    tx("确定删除选中的 ") + list.length + tx(" 个原子吗？此操作不可恢复。"),
    { danger: true, okText: "删除" });
  if (!ok) return false;
  return molDeleteSelected(list);
}
// 世界坐标中沿某个屏幕方向移动 1 Å 对应多少像素；用于把屏幕操作换算成模型位移。
function molScreenUnitsPerPixel(direction) {
  const sel = (MC.selectedAtoms || [])[0];
  let a = sel && molCurrentAtom(sel);
  // 未选中原子时也从当前模型取一个原子标定屏幕比例，供按像素换算的辅助逻辑使用。
  if (!a) {
    const atoms = molAllCurrentAtoms();
    a = atoms && atoms[0];
  }
  if (!a || !MC.viewer || !MC.viewer.modelToScreen || !direction) return 0.001;
  const p = molAtomDisplayPos(a);
  const q = { x: p.x + direction.x, y: p.y + direction.y, z: p.z + direction.z };
  let pts;
  try { pts = MC.viewer.modelToScreen([p, q]); } catch (err) { return 0.001; }
  if (!pts || pts.length < 2) return 0.001;
  const dx = pts[1].x - pts[0].x;
  const dy = pts[1].y - pts[0].y;
  const px = Math.sqrt(dx * dx + dy * dy);
  if (!isFinite(px) || px <= 1e-6) return 0.001;
  return 1 / px;
}
function molViewMoveStep(screenAxis) {
  const host = $("molCanvas");
  const span = screenAxis === "x"
    ? ((host && host.clientWidth) || window.innerWidth || 800)
    : ((host && host.clientHeight) || window.innerHeight || 600);
  const axes = molScreenAxes();
  const dir = screenAxis === "x" ? axes.right : axes.up;
  return span * 0.05 * molScreenUnitsPerPixel(dir);
}
// 绕任意单位轴旋转向量（Rodrigues 公式）。旋转轴来自 molScreenAxes()。
function molRotateVec(v, axis, angle) {
  if (!v || !axis || !isFinite(angle)) return v;
  const a = { x: axis.x || 0, y: axis.y || 0, z: axis.z || 0 };
  const n = Math.sqrt(a.x * a.x + a.y * a.y + a.z * a.z);
  if (n <= 1e-12 || Math.abs(angle) < 1e-12) return v;
  a.x /= n; a.y /= n; a.z /= n;
  const c = Math.cos(angle), s = Math.sin(angle);
  const dot = a.x * v.x + a.y * v.y + a.z * v.z;
  const cx = a.y * v.z - a.z * v.y;
  const cy = a.z * v.x - a.x * v.z;
  const cz = a.x * v.y - a.y * v.x;
  const k = 1 - c;
  return {
    x: v.x * c + cx * s + a.x * dot * k,
    y: v.y * c + cy * s + a.y * dot * k,
    z: v.z * c + cz * s + a.z * dot * k
  };
}
function molQuatRotate(q, v) {
  const x = q.x, y = q.y, z = q.z, w = q.w;
  const ix = w * v.x + y * v.z - z * v.y;
  const iy = w * v.y + z * v.x - x * v.z;
  const iz = w * v.z + x * v.y - y * v.x;
  const iw = -x * v.x - y * v.y - z * v.z;
  return {
    x: ix * w + iw * -x + iy * -z - iz * -y,
    y: iy * w + iw * -y + iz * -x - ix * -z,
    z: iz * w + iw * -z + ix * -y - iy * -x
  };
}
function molScreenAxes() {
  const v = MC.viewer;
  const q = v && v.rotationGroup && v.rotationGroup.quaternion;
  const inv = q ? { x: -q.x, y: -q.y, z: -q.z, w: q.w } : { x: 0, y: 0, z: 0, w: 1 };
  const unit = function (x, y, z) {
    const r = molQuatRotate(inv, { x: x, y: y, z: z });
    const n = Math.sqrt(r.x*r.x + r.y*r.y + r.z*r.z) || 1;
    return { x: r.x / n, y: r.y / n, z: r.z / n };
  };
  return { right: unit(1, 0, 0), up: unit(0, 1, 0), normal: unit(0, 0, 1) };
}
function molSelectedCenter() {
  let n = 0, x = 0, y = 0, z = 0;
  (MC.selectedAtoms || []).forEach(function (sel) {
    const a = molCurrentAtom(sel);
    if (!a) return;
    const p = molAtomDisplayPos(a);
    x += p.x; y += p.y; z += p.z; n++;
  });
  return n ? { x: x / n, y: y / n, z: z / n } : null;
}
function molRotateSelectedBy(axis, angle, noHistory) {
  if (!MC.viewer || !(MC.selectedAtoms || []).length) return false;
  const reason = molAtomEditBlockReason(false);
  if (reason) { toast(reason, true); return false; }
  // 单选一个原子时以原胞中心为轴，绕自身旋转不会改变坐标；多选仍绕选区中心。
  const center = (MC.selectedAtoms.length === 1 && MC.cell)
    ? molFracToCart([0.5, 0.5, 0.5], MC.cell) : molSelectedCenter();
  if (!center || !axis || !isFinite(angle) || Math.abs(angle) < 1e-9) return false;
  const snapshots = noHistory ? null : molAtomCoordSnapshots();
  MC.selectedAtoms.forEach(function (sel) {
    const a = molCurrentAtom(sel);
    if (!a) return;
    const p = molAtomDisplayPos(a);
    const r = molRotateVec({ x: p.x - center.x, y: p.y - center.y, z: p.z - center.z }, axis, angle);
    MC.atomEdits[molSelKey(sel.model, sel.index)] = {
      x: center.x + r.x, y: center.y + r.y, z: center.z + r.z
    };
  });
  molRedrawSelection();
  molFillAtomPanel(true);
  molMarkViewDirty();
  if (!noHistory) molPushTransformHistory(snapshots);
  return true;
}
// 屏幕坐标系：x 向右、y 向上、z 指向观察者。旋转只允许绕屏幕 X/Y 轴。
function molRotateSelectedScreenX(angle) {
  return molRotateSelectedBy(molScreenAxes().right, angle);
}
function molRotateSelectedScreenY(angle) {
  return molRotateSelectedBy(molScreenAxes().up, angle);
}
function molMoveSelected(dx, dy, dz, noHistory) {
  if (!MC.selectedAtoms.length) return false;
  const reason = molAtomEditBlockReason(false);
  if (reason) { toast(reason, true); return false; }
  const snapshots = noHistory ? null : molAtomCoordSnapshots();
  MC.selectedAtoms.forEach(function (sel) {
    const a = molCurrentAtom(sel);
    if (!a) return;
    const p = molAtomDisplayPos(a);
    MC.atomEdits[molSelKey(sel.model, sel.index)] = { x: p.x + dx, y: p.y + dy, z: p.z + dz };
  });
  molRedrawSelection();
  molFillAtomPanel();
  molMarkViewDirty();
  if (!noHistory) molPushTransformHistory(snapshots);
  return true;
}
// 以屏幕横/纵方向的位移量移动原子，结果换算成世界坐标增量。
function molMoveSelectedOnScreen(screenX, screenY, noHistory) {
  const axes = molScreenAxes();
  return molMoveSelected(
    screenX * axes.right.x + screenY * axes.up.x,
    screenX * axes.right.y + screenY * axes.up.y,
    screenX * axes.right.z + screenY * axes.up.z, noHistory);
}
function molMoveSelectedByPixels(dxPx, dyPx, noHistory) {
  const axes = molScreenAxes();
  return molMoveSelectedOnScreen(
    dxPx * molScreenUnitsPerPixel(axes.right),
    -dyPx * molScreenUnitsPerPixel(axes.up), noHistory);
}
// 晶胞整体变换辅助函数：当前不绑定快捷键（方向键调整视角或选中的原子），结构写回仍可保存 cell。
// 轴向、角度与屏幕位移比例与原子变换一致；原子与晶格框一起变换。
function molCellCenter() {
  if (!MC.cell || MC.cell.length < 3) return null;
  return molFracToCart([0.5, 0.5, 0.5], MC.cell);
}
function molSourceAtomRefs() {
  const out = [], seen = Object.create(null);
  function add(a, fallback) {
    if (!a) return;
    const index = Number.isInteger(a.index) ? a.index : fallback;
    const model = a.model === undefined ? 0 : a.model;
    const key = molSelKey(model, index);
    if (seen[key]) return;
    seen[key] = true;
    out.push({ model: model, index: index, a: a });
  }
  (MC.sourceFrames || []).forEach(function (frame) {
    (frame || []).forEach(function (a, i) { add(a, i); });
  });
  if (!out.length) molAllCurrentAtoms().forEach(function (a, i) { add(a, i); });
  return out;
}
function molTransformCellPoint(p, center, axis, angle, shift) {
  let q = { x: p.x, y: p.y, z: p.z };
  if (center && axis && isFinite(angle) && Math.abs(angle) > 1e-12) {
    const r = molRotateVec(
      { x: p.x - center.x, y: p.y - center.y, z: p.z - center.z }, axis, angle);
    q = { x: center.x + r.x, y: center.y + r.y, z: center.z + r.z };
  }
  if (shift) { q.x += shift.x; q.y += shift.y; q.z += shift.z; }
  return q;
}
function molApplyCellTransform(axis, angle, shift) {
  if (!MC.viewer || !MC.cell || MC.cell.length < 3) return false;
  const reason = molAtomEditBlockReason(false);
  if (reason) { toast(reason, true); return false; }
  const center = (axis && isFinite(angle) && Math.abs(angle) > 1e-12)
    ? molCellCenter() : null;
  const transform = function (p) { return molTransformCellPoint(p, center, axis, angle, shift); };
  // 先变换已有逐原子编辑，再同步原胞坐标，避免丢失用户先前的调整。
  Object.keys(MC.atomEdits || {}).forEach(function (k) {
    MC.atomEdits[k] = transform(MC.atomEdits[k]);
  });
  molSourceAtomRefs().forEach(function (ref) {
    const k = molSelKey(ref.model, ref.index);
    const p = MC.atomEdits[k] || {
      x: Number(ref.a.x) || 0, y: Number(ref.a.y) || 0, z: Number(ref.a.z) || 0
    };
    const q = transform(p);
    ref.a.x = q.x; ref.a.y = q.y; ref.a.z = q.z;
    MC.atomEdits[k] = { x: q.x, y: q.y, z: q.z };
  });
  MC.cellOrigin = transform(molCellOffset());
  if (axis && isFinite(angle) && Math.abs(angle) > 1e-12) {
    MC.cell = MC.cell.map(function (v) {
      const r = molRotateVec({ x: v[0], y: v[1], z: v[2] }, axis, angle);
      return [r.x, r.y, r.z];
    });
  }
  molApplySupercellModel();
  molRedrawCell();
  molApplyHiddenAtoms();
  molApplyAtomEdits();
  MC.viewer.render();
  molMarkViewDirty();
  return true;
}
function molRotateCellBy(axis, angle) { return molApplyCellTransform(axis, angle, null); }
function molRotateCellScreenX(angle) { return molRotateCellBy(molScreenAxes().right, angle); }
function molRotateCellScreenY(angle) { return molRotateCellBy(molScreenAxes().up, angle); }
function molMoveCell(dx, dy, dz) {
  return molApplyCellTransform(null, 0, { x: dx, y: dy, z: dz });
}
function molMoveCellOnScreen(screenX, screenY) {
  const axes = molScreenAxes();
  return molMoveCell(
    screenX * axes.right.x + screenY * axes.up.x,
    screenX * axes.right.y + screenY * axes.up.y,
    screenX * axes.right.z + screenY * axes.up.z);
}
function molElemSymbol(a) {
  const raw = String((a && (a.elem || a.atom)) || "").trim();
  return molResolveElement(raw) || raw;
}
// VASP 的元素计数按连续元素块排列；新原子插到同元素块末尾，避免
// “Si O … Si” 这种顺序导致 VASP 把末尾 Si 当成 O 读取。
function molInsertIndexForElement(base, sym) {
  let last = -1;
  (base || []).forEach(function (a, i) { if (molElemSymbol(a) === sym) last = i; });
  return last >= 0 ? last + 1 : (base || []).length;
}
function molShiftNumKey(key, ins, count) {
  const parts = String(key).split(":");
  for (let i = 1; i <= count && i < parts.length; i++) {
    const n = Number(parts[i]);
    if (Number.isFinite(n) && n >= ins) parts[i] = String(n + 1);
  }
  return parts.join(":");
}
function molShiftMapKeys(obj, ins, count, visit) {
  const out = {};
  Object.keys(obj || {}).forEach(function (key) {
    const value = obj[key];
    if (visit) visit(value);
    out[molShiftNumKey(key, ins, count)] = value;
  });
  return out;
}
// 在原胞序列中间插入原子后，同步所有按原子序号记录的编辑/样式/拾取引用。
function molShiftIndicesAfterInsert(ins) {
  MC.atomEdits = molShiftMapKeys(MC.atomEdits, ins, 1);
  MC.atomDeleted = molShiftMapKeys(MC.atomDeleted, ins, 1);
  MC.atomElementChanges = molShiftMapKeys(MC.atomElementChanges, ins, 1);
  MC.atomFixed = molShiftMapKeys(MC.atomFixed, ins, 1);
  MC.atomStyles = molShiftMapKeys(MC.atomStyles, ins, 1, function (v) {
    if (v && typeof v === "object" && Number.isInteger(v.index) && v.index >= ins) v.index++;
  });
  MC.bondStyles = molShiftMapKeys(MC.bondStyles, ins, 2, function (v) {
    if (!v) return;
    if (Number.isInteger(v.a) && v.a >= ins) v.a++;
    if (Number.isInteger(v.b) && v.b >= ins) v.b++;
  });
  MC.bondBaseOrders = molShiftMapKeys(MC.bondBaseOrders, ins, 2);
  (MC.sourceFrames || []).forEach(function (frame) {
    (frame || []).forEach(function (a) {
      if (Array.isArray(a.bonds)) {
        a.bonds = a.bonds.map(function (j) { return Number(j) >= ins ? Number(j) + 1 : j; });
      }
    });
  });
  (MC.selectedAtoms || []).forEach(function (sel) {
    if (Number.isInteger(sel.index) && sel.index >= ins) sel.index++;
  });
  (MC.atomAdditions || []).forEach(function (a) {
    if (Number.isInteger(a.index) && a.index >= ins) a.index++;
  });
  (MC.pickAtoms || []).forEach(function (a) {
    if (Number.isInteger(a.index) && a.index >= ins) a.index++;
  });
  (MC.pickBonds || []).concat((MC.bondPickShapes || []).map(function (e) { return e.bond; }))
    .forEach(function (b) {
      if (!b) return;
      if (Number.isInteger(b.a) && b.a >= ins) b.a++;
      if (Number.isInteger(b.b) && b.b >= ins) b.b++;
    });
  if (MC.styleAtom && Number.isInteger(MC.styleAtom.index) && MC.styleAtom.index >= ins) MC.styleAtom.index++;
  if (MC.styleBond) {
    if (Number.isInteger(MC.styleBond.a) && MC.styleBond.a >= ins) MC.styleBond.a++;
    if (Number.isInteger(MC.styleBond.b) && MC.styleBond.b >= ins) MC.styleBond.b++;
  }
  // 坐标弹窗按原子序号索引，插入位置之后的行要同步迁移。
  if (MC.atomPanel && MC.atomPanel.items) {
    const state = MC.atomPanel;
    const moved = {}, order = [];
    (state.order || []).forEach(function (key) {
      const item = state.items[key];
      if (!item) return;
      if (item.sel && Number.isInteger(item.sel.index) && item.sel.index >= ins) item.sel.index++;
      const next = molAtomPanelKey(item.sel);
      if (item.row) item.row.dataset.atomKey = next;
      moved[next] = item;
      order.push(next);
    });
    state.items = moved;
    state.order = order;
  }
  if (MC.atomPanelSel && Number.isInteger(MC.atomPanelSel.index) && MC.atomPanelSel.index >= ins) {
    MC.atomPanelSel.index++;
  }
  molDrawFixedLabels();
}
function molUnshiftMapKeys(obj, ins, count, visit) {
  const out = {};
  Object.keys(obj || {}).forEach(function (key) {
    const parts = String(key).split(":");
    let drop = false;
    for (let i = 1; i <= count && i < parts.length; i++) {
      const n = Number(parts[i]);
      if (!Number.isFinite(n)) continue;
      if (n === ins) { drop = true; break; }
      if (n > ins) parts[i] = String(n - 1);
    }
    if (drop) return;
    const value = obj[key];
    if (visit && visit(value) === false) return;
    out[parts.join(":")] = value;
  });
  return out;
}
// 撤销新增原子：所有按序号记录的引用同步前移，并丢弃指向被移除原子的记录。
function molShiftIndicesAfterRemove(ins) {
  MC.atomEdits = molUnshiftMapKeys(MC.atomEdits, ins, 1);
  MC.atomDeleted = molUnshiftMapKeys(MC.atomDeleted, ins, 1);
  MC.atomElementChanges = molUnshiftMapKeys(MC.atomElementChanges, ins, 1);
  MC.atomFixed = molUnshiftMapKeys(MC.atomFixed, ins, 1);
  MC.selectStyles = molUnshiftMapKeys(MC.selectStyles, ins, 1);
  MC.atomStyles = molUnshiftMapKeys(MC.atomStyles, ins, 1, function (v) {
    if (!v || typeof v !== "object") return;
    if (Number.isInteger(v.index) && v.index === ins) return false;
    if (Number.isInteger(v.index) && v.index > ins) v.index--;
  });
  MC.bondStyles = molUnshiftMapKeys(MC.bondStyles, ins, 2, function (v) {
    if (!v) return;
    if ((Number.isInteger(v.a) && v.a === ins) || (Number.isInteger(v.b) && v.b === ins)) return false;
    if (Number.isInteger(v.a) && v.a > ins) v.a--;
    if (Number.isInteger(v.b) && v.b > ins) v.b--;
  });
  MC.bondBaseOrders = molUnshiftMapKeys(MC.bondBaseOrders, ins, 2);
  (MC.sourceFrames || []).forEach(function (frame) {
    (frame || []).forEach(function (a) {
      if (Array.isArray(a.bonds)) {
        a.bonds = a.bonds.map(function (j) { return Number(j); })
          .filter(function (j) { return j !== ins; })
          .map(function (j) { return j > ins ? j - 1 : j; });
      }
    });
  });
  MC.selectedAtoms = (MC.selectedAtoms || []).filter(function (sel) {
    return !(Number.isInteger(sel.index) && sel.index === ins);
  }).map(function (sel) {
    if (Number.isInteger(sel.index) && sel.index > ins) sel.index--;
    return sel;
  });
  MC.atomAdditions = (MC.atomAdditions || []).filter(function (a) {
    return !(a.model === 0 && a.index === ins);
  }).map(function (a) {
    if (a.model === 0 && a.index > ins) a.index--;
    return a;
  });
  MC.pickAtoms = (MC.pickAtoms || []).filter(function (a) {
    return !(Number.isInteger(a.index) && a.index === ins);
  }).map(function (a) {
    if (Number.isInteger(a.index) && a.index > ins) a.index--;
    return a;
  });
  const dropBond = function (b) {
    return (Number.isInteger(b.a) && b.a === ins) || (Number.isInteger(b.b) && b.b === ins);
  };
  const shiftBond = function (b) {
    if (Number.isInteger(b.a) && b.a > ins) b.a--;
    if (Number.isInteger(b.b) && b.b > ins) b.b--;
    return b;
  };
  MC.pickBonds = (MC.pickBonds || []).filter(function (b) { return !b || !dropBond(b); }).map(shiftBond);
  MC.bondPickShapes = (MC.bondPickShapes || []).filter(function (e) {
    return !e || !e.bond || !dropBond(e.bond);
  }).map(function (e) { if (e && e.bond) shiftBond(e.bond); return e; });
  if (MC.styleAtom && Number.isInteger(MC.styleAtom.index)) {
    if (MC.styleAtom.index === ins) MC.styleAtom = null;
    else if (MC.styleAtom.index > ins) MC.styleAtom.index--;
  }
  if (MC.styleBond) {
    if ((Number.isInteger(MC.styleBond.a) && MC.styleBond.a === ins) ||
        (Number.isInteger(MC.styleBond.b) && MC.styleBond.b === ins)) MC.styleBond = null;
    else shiftBond(MC.styleBond);
  }
  if (MC.atomPanel && MC.atomPanel.items) {
    const state = MC.atomPanel, moved = {}, order = [];
    (state.order || []).forEach(function (key) {
      const item = state.items[key];
      if (!item) return;
      if (item.sel && Number.isInteger(item.sel.index) && item.sel.index === ins) {
        if (item.row && item.row.parentNode) item.row.parentNode.removeChild(item.row);
        return;
      }
      if (item.sel && Number.isInteger(item.sel.index) && item.sel.index > ins) item.sel.index--;
      const next = molAtomPanelKey(item.sel);
      if (item.row) item.row.dataset.atomKey = next;
      moved[next] = item;
      order.push(next);
    });
    state.items = moved;
    state.order = order;
  }
  if (MC.atomPanelSel && Number.isInteger(MC.atomPanelSel.index)) {
    if (MC.atomPanelSel.index === ins) MC.atomPanelSel = null;
    else if (MC.atomPanelSel.index > ins) MC.atomPanelSel.index--;
  }
  molDrawFixedLabels();
}
function molRemoveAddedAtom(ins) {
  const base = MC.sourceFrames && MC.sourceFrames[0];
  if (!base || !Number.isInteger(ins) || ins < 0 || ins >= base.length) return false;
  base.splice(ins, 1);
  base.forEach(function (a, i) { a.index = i; a.serial = i; });
  molShiftIndicesAfterRemove(ins);
  molApplySupercellModel();
  if (MC.selectMode && (MC.selectedAtoms || []).length) molRedrawSelection();
  if (MC.viewer) MC.viewer.render();
  molMarkViewDirty();
  return true;
}
// 分数坐标输入 → 笛卡尔 Å 模型坐标；record 记录分数坐标，供写回与存档复用。
function molAddAtomToModel(symbol, frac, record) {
  const sym = molResolveElement(symbol) || String(symbol || "").trim();
  if (!sym || !MC.viewer || !MC.cell || !MC.sourceFrames || !MC.sourceFrames[0]) return false;
  const f = [Number(frac[0]) || 0, Number(frac[1]) || 0, Number(frac[2]) || 0];
  const cart = molFracToCart(f, MC.cell);
  if (!cart) return false;
  const base = MC.sourceFrames[0];
  const ins = molInsertIndexForElement(base, sym);
  molShiftIndicesAfterInsert(ins);
  base.splice(ins, 0, { index: ins, serial: ins, elem: sym, atom: sym,
                        x: cart.x, y: cart.y, z: cart.z, bonds: [], bondOrder: [], style: {} });
  base.forEach(function (a, i) { a.index = i; a.serial = i; });
  if (record !== false) {
    MC.atomAdditions.push({
      model: 0, index: ins, elem: sym, fx: f[0], fy: f[1], fz: f[2], coord: "frac"
    });
    molPushAtomHistory({ type: "add", atoms: [
      { model: 0, index: ins, elem: sym, fx: f[0], fy: f[1], fz: f[2] }
    ] });
  }
  molApplySupercellModel();
  if (MC.selectMode && (MC.selectedAtoms || []).length) molRedrawSelection();
  if (MC.atomPanelSel) molFillAtomPanel(true);
  MC.viewer.render();
  molMarkViewDirty();
  return true;
}

// —— 基于已有原子继续构建：按键添原子 / 补氢 / 碳环 ——
function molVecUnit(v) {
  const x = Number(v && v.x) || 0, y = Number(v && v.y) || 0, z = Number(v && v.z) || 0;
  const n = Math.sqrt(x * x + y * y + z * z);
  if (!(n > 1e-9)) return { x: 1, y: 0, z: 0 };
  return { x: x / n, y: y / n, z: z / n };
}
function molVecCross(a, b) {
  return { x: a.y * b.z - a.z * b.y, y: a.z * b.x - a.x * b.z, z: a.x * b.y - a.y * b.x };
}
function molPerpPair(dir) {
  const d = molVecUnit(dir);
  const ref = Math.abs(d.z) < 0.9 ? { x: 0, y: 0, z: 1 } : { x: 1, y: 0, z: 0 };
  const u = molVecUnit(molVecCross(ref, d));
  return [u, molVecCross(d, u)];
}
function molBaseAtom(index) {
  const base = MC.sourceFrames && MC.sourceFrames[0];
  return base && Number.isInteger(index) && base[index] ? base[index] : null;
}
// 当前显示的元素：元素替换后以替换值为准，否则取 3Dmol 原子（已同步替换），最后回退源帧。
function molDisplayedElemAt(index) {
  const change = MC.atomElementChanges && MC.atomElementChanges[molSelKey(0, index)];
  if (change) return molResolveElement(change) || String(change).trim();
  const cur = molCurrentAtom({ model: 0, index: index });
  if (cur) return molElemSymbol(cur);
  return molElemSymbol(molBaseAtom(index));
}
function molAtomDisplayPoint(index) {
  const a = molBaseAtom(index);
  if (!a) return null;
  // 源帧原子没有 model 字段（undefined），直接传给 molAtomDisplayPos 会用
  // "undefined:index" 查不到 atomEdits（键为 "0:index"），导致拖动/移动（未存档）
  // 的位置不生效。补上 model:0 再取显示坐标。
  return molAtomDisplayPos(a.model === undefined ? Object.assign({}, a, { model: 0 }) : a);
}
// 已有成键方向：以“当前显示”的原子和键为准，而不是源帧原始 bonds。
// 只统计真正渲染出来的键（键级 > 0）且两端原子未被删除（含未存档的删除），
// 端点用显示坐标（含 atomEdits 与超胞平移），这样未存档的编辑也立即生效。
function molBondDirections(index) {
  const p = molAtomDisplayPoint(index);
  if (!p) return [];
  const dirs = [];
  molEachBond(function (bond, low, high) {
    if (bond.model !== 0 || (bond.a !== index && bond.b !== index)) return;
    if (!molAtomVisible(low) || !molAtomVisible(high)) return;
    if (MC.atomDeleted[molSelKey(bond.model, bond.a)] ||
        MC.atomDeleted[molSelKey(bond.model, bond.b)]) return;
    const st = MC.bondStyles[molBondKey(bond)];
    const order = molClampBondOrder(molBondOrderValue(st, bond, low, high));
    if (order === 0 || order === null) return;  // 隐藏（键级 0）的键不占方向
    const other = bond.a === index ? high : low;
    // 用源帧原子的显示坐标：molEachBond 的 viewer 原子 model 为 undefined，
    // 直接传给 molAtomDisplayPos 会用 "undefined:index" 查不到 atomEdits（键 "0:index"），
    // 导致用户拖动（未存档）的位置不生效。molAtomDisplayPoint 走源帧+atomEdits，正确。
    const op = molAtomDisplayPoint(other.index);
    if (!op) return;
    const d = molVecSub(op, p);
    if (molVecLen(d) < 1e-6) return;
    dirs.push(molVecUnit(d));
  });
  return dirs;
}
// 空闲方向：在球面上选一个与所有已有键夹角都尽量接近“目标键角”的方向，
// 目标角取已有键两两夹角的均值（保留中心原子的实际 sp2/sp3 几何），
// 缺省按四面体角 109.47°。这样新增原子/键的方向符合已有成键规则，而不是简单反向。
function molFreeDirection(index) {
  const dirs = molBondDirections(index);
  if (!dirs.length) return { x: 1, y: 0, z: 0 };
  let target = 109.47, sum = 0, pairs = 0;
  for (let i = 0; i < dirs.length; i++) {
    for (let j = i + 1; j < dirs.length; j++) {
      const dot = dirs[i].x * dirs[j].x + dirs[i].y * dirs[j].y + dirs[i].z * dirs[j].z;
      sum += Math.acos(Math.max(-1, Math.min(1, dot))) * 180 / Math.PI;
      pairs++;
    }
  }
  if (pairs) target = Math.max(60, Math.min(150, sum / pairs));
  const total = 1024, golden = Math.PI * (3 - Math.sqrt(5));
  let best = null, bestErr = Infinity;
  for (let i = 0; i < total; i++) {
    const y = 1 - (i + 0.5) * 2 / total;
    const rr = Math.sqrt(Math.max(0, 1 - y * y));
    const th = golden * i;
    const c = { x: Math.cos(th) * rr, y: y, z: Math.sin(th) * rr };
    let err = 0;
    for (let k = 0; k < dirs.length; k++) {
      const dot = c.x * dirs[k].x + c.y * dirs[k].y + c.z * dirs[k].z;
      const ang = Math.acos(Math.max(-1, Math.min(1, dot))) * 180 / Math.PI;
      err += Math.abs(ang - target);
    }
    if (err < bestErr) { bestErr = err; best = c; }
  }
  return best || { x: 1, y: 0, z: 0 };
}
function molCovalentRadius(elem) {
  return MOL_ATOM_RADII[molElemKey(elem)] || 0.9;
}
// 斐波那契球面撒点：逐个挑与已有方向夹角最接近“理想键角”的方向。
// 理想角按已有键+待加方向总数推断：4→四面体 109.47°，3→平面 120°，2→180°，
// 其余取已有方向两两夹角均值（保留中心原子实际几何）。从零补 4 个氢会得到
// 接近正四面体的分布，而不是旧算法那种相反/垂直的 180°/90°。
function molSpreadDirections(existing, count) {
  const used = (existing || []).slice();
  const totalDirs = used.length + count;
  let target;
  if (totalDirs === 4) target = 109.47;
  else if (totalDirs === 3) target = 120;
  else if (totalDirs === 2) target = 180;
  else {
    let sum = 0, pairs = 0;
    for (let i = 0; i < used.length; i++) {
      for (let j = i + 1; j < used.length; j++) {
        const dot = used[i].x * used[j].x + used[i].y * used[j].y + used[i].z * used[j].z;
        sum += Math.acos(Math.max(-1, Math.min(1, dot))) * 180 / Math.PI;
        pairs++;
      }
    }
    target = pairs ? Math.max(60, Math.min(180, sum / pairs)) : 109.47;
  }
  const total = Math.max(1024, count * 256);
  const cand = [], golden = Math.PI * (3 - Math.sqrt(5));
  for (let i = 0; i < total; i++) {
    const y = 1 - (i + 0.5) * 2 / total;
    const r = Math.sqrt(Math.max(0, 1 - y * y));
    const th = golden * i;
    cand.push({ x: Math.cos(th) * r, y: y, z: Math.sin(th) * r });
  }
  const out = [];
  for (let k = 0; k < count; k++) {
    let best = null, bestErr = Infinity;
    cand.forEach(function (c) {
      let err = 0;
      used.forEach(function (d) {
        const dot = c.x * d.x + c.y * d.y + c.z * d.z;
        const ang = Math.acos(Math.max(-1, Math.min(1, dot))) * 180 / Math.PI;
        err += Math.abs(ang - target);
      });
      if (err < bestErr) { bestErr = err; best = c; }
    });
    if (!best) break;
    out.push(best); used.push(best);
  }
  return out;
}
// 一条键在页面上的显示键级（逐键覆盖 + 全局键级设定都算在内）。
function molDisplayedOrderAt(index) {
  let used = 0;
  molEachBond(function (bond, low, high) {
    if (bond.model !== 0 || (bond.a !== index && bond.b !== index)) return;
    // 只统计两端仍显示的键：删除（隐藏）的邻居不再占用价态。
    if (MC.atomDeleted[molSelKey(bond.model, bond.a)] ||
        MC.atomDeleted[molSelKey(bond.model, bond.b)]) return;
    const st = MC.bondStyles[molBondKey(bond)];
    const n = molClampBondOrder(molBondOrderValue(st, bond, low, high));
    used += (n === null || !isFinite(n)) ? 1 : n;
  });
  return used;
}
// 按中心原子剩余价态和新元素典型价态推断新键的键级。
function molSuggestedBondOrder(index, elem) {
  const a = molBaseAtom(index);
  if (!a) return 1;
  const left = molElementValence(molDisplayedElemAt(index)) - molDisplayedOrderAt(index);
  const right = molElementValence(elem);
  const value = molClampBondOrder(Math.min(left, right));
  return value !== null && value >= 0.5 ? value : null;
}
// 新增原子不能与现有原子（含超胞镜像）或彼此重叠/过近。阈值取 covalent 半径和的 72%。
function molSpecsTooClose(specs) {
  const limit = 0.72;
  const existing = (molAllCurrentAtoms() || []).filter(molAtomVisible).map(function (a) {
    return { pos: molAtomDisplayPos(a), radius: molCovalentRadius(molElemSymbol(a)) };
  });
  for (let i = 0; i < specs.length; i++) {
    const si = specs[i], sym = molResolveElement(si.elem) || String(si.elem || "").trim();
    const ri = molCovalentRadius(sym);
    for (let j = 0; j < existing.length; j++) {
      const e = existing[j];
      if (!e.pos || !isFinite(e.radius)) continue;
      if (molVecLen(molVecSub(si.pos, e.pos)) < limit * (ri + e.radius)) return true;
    }
    for (let j = 0; j < i; j++) {
      const sj = specs[j], rj = molCovalentRadius(molResolveElement(sj.elem) || sj.elem);
      if (molVecLen(molVecSub(si.pos, sj.pos)) < limit * (ri + rj)) return true;
    }
  }
  return false;
}
// 上一次批量新增是否因原子过近被拦截；调用方据此避免用笼统的失败提示覆盖具体提醒。
let molLastAddClashed = false;
// 批量插入原子。specs: [{elem, pos, bonds:[ref名], order, ref}]；
// anchors: {ref名: 当前原胞下标}；extraBonds: [[refA, refB, order]]。
// 所有引用名在每次插入后自动跟随序号偏移，因此建环不需要手工重算下标。
function molAddBuiltAtoms(specs, anchors, extraBonds) {
  molLastAddClashed = false;
  const reason = molAtomEditBlockReason(true);
  if (reason) { toast(reason, true); return 0; }
  const base = MC.sourceFrames && MC.sourceFrames[0];
  if (!base || !MC.cell || !MC.viewer || !(specs || []).length) return 0;
  if (molSpecsTooClose(specs)) {
    molLastAddClashed = true;
    toast(tx("新原子与其他原子重叠或距离过近，已取消添加"), true);
    return 0;
  }
  const refs = Object.assign({}, anchors || {});
  const added = [];
  const shiftRefs = function (ins) {
    Object.keys(refs).forEach(function (k) { if (refs[k] >= ins) refs[k]++; });
  };
  specs.forEach(function (spec) {
    const sym = molResolveElement(spec.elem) || String(spec.elem || "").trim();
    if (!sym) return;
    const ins = molInsertIndexForElement(base, sym);
    molShiftIndicesAfterInsert(ins);
    shiftRefs(ins);
    const frac = molCartToFrac(spec.pos, MC.cell) || [0, 0, 0];
    const order = spec.order === undefined ? 1 : spec.order;
    const atom = { index: ins, serial: ins, elem: sym, atom: sym,
                   x: spec.pos.x, y: spec.pos.y, z: spec.pos.z,
                   bonds: [], bondOrder: [], style: {} };
    base.splice(ins, 0, atom);
    (spec.bonds || []).forEach(function (ref) {
      const j = refs[ref];
      if (!Number.isInteger(j) || j < 0 || j >= base.length || j === ins) return;
      if (atom.bonds.indexOf(j) < 0) { atom.bonds.push(j); atom.bondOrder.push(order); }
      const other = base[j];
      if (!Array.isArray(other.bonds)) other.bonds = [];
      if (!Array.isArray(other.bondOrder)) other.bondOrder = [];
      if (other.bonds.indexOf(ins) < 0) { other.bonds.push(ins); other.bondOrder.push(order); }
    });
    if (spec.ref) refs[spec.ref] = ins;
    MC.atomAdditions.push({ model: 0, index: ins, elem: sym,
                            fx: frac[0], fy: frac[1], fz: frac[2], coord: "frac" });
    added.push({ model: 0, index: ins, elem: sym, fx: frac[0], fy: frac[1], fz: frac[2] });
  });
  (extraBonds || []).forEach(function (eb) {
    const ai = refs[eb[0]], bi = refs[eb[1]];
    if (!Number.isInteger(ai) || !Number.isInteger(bi) || ai === bi ||
        ai >= base.length || bi >= base.length) return;
    const a = base[ai], b = base[bi], order = eb[2] === undefined ? 1 : eb[2];
    if (a.bonds.indexOf(bi) < 0) { a.bonds.push(bi); a.bondOrder.push(order); }
    if (b.bonds.indexOf(ai) < 0) { b.bonds.push(ai); b.bondOrder.push(order); }
  });
  if (!added.length) return 0;
  base.forEach(function (a, i) { a.index = i; a.serial = i; });
  molPushAtomHistory({ type: "add", atoms: added });
  molApplySupercellModel();
  if (MC.selectMode && (MC.selectedAtoms || []).length) molRedrawSelection();
  if (MC.atomPanelSel) molFillAtomPanel(true);
  MC.viewer.render();
  molMarkViewDirty();
  return added.length;
}
// 加一条键并接上元素输入框指定的原子；indices 由点击落点提供，缺省用当前选中原子。
function molAddBondedElement(indices) {
  const reason = molAtomEditBlockReason(true);
  if (reason) { toast(reason, true); return false; }
  const input = $("molAddElem");
  const sym = input ? molResolveElement(input.value) : null;
  if (!sym) { toast(tx("元素名或符号无效"), true); return false; }
  const list = Array.isArray(indices)
    ? indices.filter(function (i) { return Number.isInteger(i); }).map(function (i) { return { index: i }; })
    : molAtomPanelSelections();
  const anchors = {}, specs = [];
  let n = 0, full = 0;
  list.forEach(function (sel) {
    const idx = sel && sel.index;
    const a = molBaseAtom(idx);
    const p = molAtomDisplayPoint(idx);
    if (!a || !p) return;
    // 元素、价态都以当前显示的原子为准（元素替换、删除邻居都已生效）。
    const shownElem = molDisplayedElemAt(idx);
    const ref = "a" + n;
    anchors[ref] = idx;
    if (sym === "H") {
      // 氢按剩余价态一次补满；其他元素仍只加一个。
      const remain = Math.min(4, Math.round(molElementValence(shownElem) - molDisplayedOrderAt(idx)));
      if (!(remain > 0)) { full++; return; }
      const dist = molCovalentRadius(shownElem) + molCovalentRadius("H") + 0.02;
      molSpreadDirections(molBondDirections(idx), remain).forEach(function (dir, k) {
        specs.push({ elem: "H", ref: "h" + n + "_" + k, bonds: [ref], order: 1,
                     pos: { x: p.x + dir.x * dist, y: p.y + dir.y * dist, z: p.z + dir.z * dist } });
      });
      n++;
      return;
    }
    const order = molSuggestedBondOrder(idx, sym);
    if (order === null) { full++; return; }
    const dir = molFreeDirection(idx);
    const baseDist = molCovalentRadius(shownElem) + molCovalentRadius(sym) + 0.02;
    const dist = baseDist * (order >= 3 ? 0.88 : (order === 2 ? 0.94 : 1));
    specs.push({ elem: sym, ref: "n" + n, bonds: [ref], order: order,
                 pos: { x: p.x + dir.x * dist, y: p.y + dir.y * dist, z: p.z + dir.z * dist } });
    n++;
  });
  if (!specs.length) {
    toast(tx(full ? "所选原子的剩余价键不足，未添加原子" : "请先选择原子"), true, $("molAddBonded"));
    return false;
  }
  if (!molAddBuiltAtoms(specs, anchors)) {
    if (!molLastAddClashed) toast(tx("新增原子失败"), true);
    return false;
  }
  toast(tx("已按键添加原子") + " " + sym + " (" + tx("键级") + " " + specs[0].order + ")", false, $("molAddBonded"));
  molHideAddPanel();
  return true;
}
// 接一个碳环（4–8 元）：有锚点时挂在锚点上，否则按 opts.center 或晶胞中心新建。
function molAddCarbonRing(size, opts) {
  const reason = molAtomEditBlockReason(true);
  if (reason) { toast(reason, true); return false; }
  const n = Math.min(8, Math.max(4, Math.round(Number(size) || 6)));
  const sels = molAtomPanelSelections();
  const selected = sels.length ? sels[0] : null;
  const anchorIndex = opts && opts.anchorIndex !== undefined
    ? opts.anchorIndex : (selected && selected.index);
  const L = 1.54, R = L / (2 * Math.sin(Math.PI / n));
  const p = Number.isInteger(anchorIndex) ? molAtomDisplayPoint(anchorIndex) : null;
  const dir = p ? molFreeDirection(anchorIndex) : { x: 0, y: 0, z: 1 };
  let center = opts && opts.center;
  if (!center) {
    center = p
      ? { x: p.x + dir.x * (L + R), y: p.y + dir.y * (L + R), z: p.z + dir.z * (L + R) }
      : molFracToCart([0.5, 0.5, 0.5], MC.cell);
  }
  if (!center) { toast(tx("新增原子失败"), true); return false; }
  // 环平面包含 dir：首原子位于 center - dir*R，正好朝向锚点原子。
  const perp = molPerpPair(dir)[0];
  const anchors = {}, specs = [], extraBonds = [];
  if (p) anchors.anchor = anchorIndex;
  for (let k = 0; k < n; k++) {
    const th = Math.PI + 2 * Math.PI * k / n;
    const ref = "c" + k;
    const bonds = k ? ["c" + (k - 1)] : (p ? ["anchor"] : []);
    specs.push({ elem: "C", ref: ref, bonds: bonds, order: 1,
                 pos: { x: center.x + R * (Math.cos(th) * dir.x + Math.sin(th) * perp.x),
                        y: center.y + R * (Math.cos(th) * dir.y + Math.sin(th) * perp.y),
                        z: center.z + R * (Math.cos(th) * dir.z + Math.sin(th) * perp.z) } });
  }
  extraBonds.push(["c" + (n - 1), "c0", 1]);
  if (!molAddBuiltAtoms(specs, anchors, extraBonds)) {
    if (!molLastAddClashed) toast(tx("新增原子失败"), true);
    return false;
  }
  toast(tx("已添加碳环") + " (" + n + ")", false, $("molAddRingBtn"));
  molHideAddPanel();
  return true;
}
function molSelectionBox(host, d, ev) {
  let box = host.querySelector(".mol-sel-box");
  if (!box) {
    box = document.createElement("div");
    box.className = "mol-sel-box";
    const hr = host.getBoundingClientRect();
    const wr = ($("molView") && $("molView").querySelector(".mol-win")) ?
      $("molView").querySelector(".mol-win").getBoundingClientRect() : hr;
    box.style.left = (hr.left - wr.left) + "px";
    box.style.top = (hr.top - wr.top) + "px";
    host.appendChild(box);
  }
  const hr = host.getBoundingClientRect();
  box.style.width = Math.abs(ev.clientX - d.cx) + "px";
  box.style.height = Math.abs(ev.clientY - d.cy) + "px";
  box.style.left = Math.min(ev.clientX, d.cx) - hr.left + "px";
  box.style.top = Math.min(ev.clientY, d.cy) - hr.top + "px";
}
function molRemoveSelectionBox(host) {
  const box = host && host.querySelector(".mol-sel-box");
  if (box && box.parentNode) box.parentNode.removeChild(box);
}
function molBoxSelect(d, ev, opts) {
  if (!MC.viewer || !MC.viewer.modelToScreen) return;
  const x0 = Math.min(d.x, ev.pageX), x1 = Math.max(d.x, ev.pageX);
  const y0 = Math.min(d.y, ev.pageY), y1 = Math.max(d.y, ev.pageY);
  // Ctrl/⌘+Shift 框选键：按当前投影中键的中点判定；隐藏（键级 0）键不参与。
  if (opts && opts.kind === "bond") {
    const v = MC.viewer;
    const host = $("molCanvas");
    molRefreshViewMatrices(v);
    const off = molFitCanvasOffset(v, host);
    const picked = [];
    molEachBond(function (bond, low, high) {
      if (!molAtomVisible(low) || !molAtomVisible(high)) return;
      const st = MC.bondStyles[molBondKey(bond)];
      if (molBondOrderValue(st, bond, low, high) === 0) return;
      const a = molAtomDisplayPos(low), b = molAtomDisplayPos(high);
      if (!a || !b) return;
      const sa = molLocalScreen(v, host, a, off), sb = molLocalScreen(v, host, b, off);
      if (!sa || !sb) return;
      const mx = (sa.x + sb.x) / 2 + off.x, my = (sa.y + sb.y) / 2 + off.y;
      if (mx >= x0 && mx <= x1 && my >= y0 && my <= y1)
        picked.push({ model: bond.model, a: bond.a, b: bond.b });
    });
    MC.pickBonds = picked;
    MC.pickAtoms = [];
    molDrawMeasure();
    molMarkViewDirty();
    return;
  }
  const atoms = molAllCurrentAtoms().filter(molAtomVisible);
  if (!atoms.length) return;
  let pts = [];
  try { pts = MC.viewer.modelToScreen(atoms); } catch (err) { return; }
  if (pts && !Array.isArray(pts)) pts = [pts];
  const picked = [];
  atoms.forEach(function (a, i) {
    const pt = pts[i];
    if (!pt) return;
    if (pt.x >= x0 && pt.x <= x1 && pt.y >= y0 && pt.y <= y1)
      picked.push({ model: a.model, index: a.index, elem: a.elem });
  });
  MC.selectedAtoms = picked;
  molAfterSelectionChange(ev, opts);
}
// 按屏幕坐标拾取原子；与选择模式共用同一套射线 + 屏幕最近点逻辑。
// withDistance=true 时返回 {obj,distance}，供“原子 vs 键”比较命中优先级。
// 点到“屏幕线段 + 半径”胶囊的命中信息：{inside, norm}。
// inside 表示落在显示范围内；norm 是到轴线的归一化距离（0 轴心、1 边缘），用于同一格内比较前后。
function molPointCapsule(px, py, ax, ay, bx, by, r) {
  const vx = bx - ax, vy = by - ay;
  const len2 = vx * vx + vy * vy;
  let u = 0;
  if (len2 > 1e-9) u = Math.max(0, Math.min(1, ((px - ax) * vx + (py - ay) * vy) / len2));
  const dx = px - (ax + vx * u), dy = py - (ay + vy * u);
  const d = Math.sqrt(dx * dx + dy * dy);
  return { inside: d <= r, norm: r > 0 ? Math.min(1, d / r) : 1, d: d, u: u };
}
// 屏幕空间深度：越小越靠前。沿线段按 u 插值并用横截面鼓起量修正到前表面。
function molCapsuleDepth(ca, cb, fa, fb, u, norm) {
  const cc = molClipMix(ca, cb, u);
  const fc = molClipMix(fa, fb, u);
  if (!cc || !fc) return null;
  const bulge = Math.sqrt(Math.max(0, 1 - norm * norm));
  const s = molClipMix(cc, fc, bulge);
  if (!s || !(Math.abs(s.w) > 1e-12)) return null;
  const depth = s.z / s.w;
  return isFinite(depth) ? depth : null;
}
// 按“显示出来的几何”拾取：原子只有点在可见球投影圆内才算命中，
// 键只有点在可见键投影胶囊内才算命中；都不在则空白。重叠处取屏幕深度更靠前者。
// 返回 { kind:'atom'|'bond', obj, depth, ev } 或 null。
function molPickDisplayed(ev, kinds) {
  const v = MC.viewer, host = $("molCanvas");
  if (!v || !ev || typeof v.modelToScreen !== "function") return null;
  molRefreshViewMatrices(v);
  const off = molFitCanvasOffset(v, host);
  const px = ev.pageX, py = ev.pageY;
  const wantAtom = !kinds || kinds.indexOf("atom") >= 0;
  const wantBond = !kinds || kinds.indexOf("bond") >= 0;
  let best = null;
  function take(kind, obj, hit, ca, cb, fa, fb) {
    const depth = molCapsuleDepth(ca, cb, fa, fb, hit.u, hit.norm);
    if (depth === null) return;
    // norm 作为深度的次级排序：同深度时更靠近轴心者胜出。
    const score = depth + hit.norm * 1e-5;
    if (!best || score < best.score) best = { kind: kind, obj: obj, depth: depth, score: score };
  }
  if (wantAtom && molAtomsVisible !== false) {
    (molAllCurrentAtoms() || []).forEach(function (atom) {
      if (!molAtomVisible(atom)) return;
      const style = atom && atom.style && atom.style.sphere;
      if (style && style.hidden) return;
      const p = molAtomDisplayPos(atom);
      if (!p) return;
      const s = molLocalScreen(v, host, p, off);
      if (!s) return;
      const r = molDisplayAtomRadius(atom, style);
      const dirs = molOccluderDirs(v);
      const front = dirs ? dirs.front : { x: 0, y: 0, z: 1 };
      const fp = { x: p.x + front.x*r, y: p.y + front.y*r, z: p.z + front.z*r };
      const ca = molProjectClip(v, p), fa = molProjectClip(v, fp);
      if (!ca || !fa) return;
      // 屏幕像素半径：把显示球半径投到屏幕右/上方向，取较大者；命中范围与看到的大小一致。
      let rpx = 2;
      try {
        const right = dirs ? dirs.right : { x: 1, y: 0, z: 0 };
        const up = dirs ? dirs.up : { x: 0, y: 1, z: 0 };
        [right, up].forEach(function (d) {
          const q = v.modelToScreen({ x: p.x + d.x*r, y: p.y + d.y*r, z: p.z + d.z*r });
          if (q) rpx = Math.max(rpx, Math.sqrt((q.x-off.x-s.x)*(q.x-off.x-s.x)+(q.y-off.y-s.y)*(q.y-off.y-s.y)));
        });
      } catch (err) { /* 用默认像素半径 */ }
      const hit = molPointCapsule(px - off.x, py - off.y, s.x, s.y, s.x, s.y, rpx);
      if (hit.inside) take("atom", atom, hit, ca, ca, fa, fa);
    });
  }
  if (wantBond && molBondsVisible !== false) {
    molEachBond(function (bond, low, high) {
      if (!molAtomVisible(low) || !molAtomVisible(high)) return;
      const st = MC.bondStyles[molBondKey(bond)];
      if (molBondOrderValue(st, bond, low, high) === 0) return;
      const radius = (st && typeof st.radius === "number" ? st.radius : molBondRadius);
      if (!(radius > 1e-4)) return;
      const a = molAtomDisplayPos(low), b = molAtomDisplayPos(high);
      if (!a || !b) return;
      const sa = molLocalScreen(v, host, a, off), sb = molLocalScreen(v, host, b, off);
      if (!sa || !sb) return;
      const dirs = molOccluderDirs(v);
      const front = dirs ? dirs.front : { x: 0, y: 0, z: 1 };
      const ca = molProjectClip(v, a), cb = molProjectClip(v, b);
      const fa = molProjectClip(v, { x: a.x + front.x*radius, y: a.y + front.y*radius, z: a.z + front.z*radius });
      const fb = molProjectClip(v, { x: b.x + front.x*radius, y: b.y + front.y*radius, z: b.z + front.z*radius });
      if (!ca || !cb || !fa || !fb) return;
      // 屏幕键宽：把模型半径投到屏幕右方向量得像素半径，保证“在键显示范围内”。
      let rp = 2;
      try {
        const s0 = v.modelToScreen(a);
        const s1 = v.modelToScreen({ x: a.x + (dirs ? dirs.right.x : 1)*radius,
                                     y: a.y + (dirs ? dirs.right.y : 0)*radius,
                                     z: a.z + (dirs ? dirs.right.z : 0)*radius });
        if (s0 && s1) rp = Math.max(2, Math.sqrt((s1.x-s0.x)*(s1.x-s0.x)+(s1.y-s0.y)*(s1.y-s0.y)));
      } catch (err) { /* 用默认像素半径 */ }
      const hit = molPointCapsule(px - off.x, py - off.y, sa.x, sa.y, sb.x, sb.y, rp);
      if (hit.inside) take("bond", bond, hit, ca, cb, fa, fb);
    });
  }
  return best;
}
function molPickAtomAt(ev, withDistance) {
  const hit = molPickDisplayed(ev, ["atom"]);
  if (!hit || hit.kind !== "atom") return null;
  return withDistance ? { obj: hit.obj, distance: hit.depth } : hit.obj;
}
function molClickSelect(ev, opts) {
  const kind = opts && opts.kind;
  const additive = opts && typeof opts.additive === "boolean"
    ? opts.additive : !!(ev && (ev.ctrlKey || ev.metaKey));
  // Ctrl/⌘+Shift：只拾取键；命中即累加选中，重复命中取消，亮黄色高亮线实时绘制。
  if (kind === "bond") {
    const hit = molPickDisplayed(ev, ["bond"]);
    if (hit && hit.kind === "bond") molSelectBond(hit.obj, true);
    else {
      // 空白处：与选中原子一致，取消全部已选键并清掉黄色高亮线。
      MC.pickBonds = [];
      molDrawMeasure();
      molMarkViewDirty();
    }
    return;
  }
  // Ctrl/⌘ 或 Shift：只拾取原子，避免透明键圆柱抢先命中。
  if (kind === "atom") {
    const hit = molPickDisplayed(ev, ["atom"]);
    if (hit && hit.kind === "atom") {
      const picked = hit.obj;
      molSelectAtom({ model: picked.model, index: picked.index, elem: picked.elem },
        additive, ev, opts);
    } else if (!additive) {
      // Shift+点空白同时取消已选原子和键，与键选择模式的清除行为一致。
      MC.selectedAtoms = [];
      MC.pickBonds = [];
      molDrawMeasure();
      molAfterSelectionChange(ev, opts);
    }
    return;
  }
  const hit = molPickDisplayed(ev);
  if (hit && hit.kind === "bond" && (MC.selectMode || MC.measureMode)) {
    molSelectBond(hit.obj, additive);
    return;
  }
  if (hit && hit.kind === "atom") {
    const picked = hit.obj;
    molSelectAtom({ model: picked.model, index: picked.index, elem: picked.elem },
      additive, ev, opts);
    return;
  }
  MC.selectedAtoms = [];
  MC.pickBonds = [];
  molDrawMeasure();
  molAfterSelectionChange(ev, opts);
}

// 点击添加模式：无选中原子时，由下一次画布点击决定加键/加环的落点。
let molPendingAdd = null;
function molSetPendingAdd(kind, size) {
  molPendingAdd = { kind: kind, size: size || 6 };
  document.body.classList.add("mol-pending-add");
  MC.longPressHandled = true;
  setTimeout(function () { MC.longPressHandled = false; }, 400);
}
function molCancelPendingAdd() {
  if (!molPendingAdd) return false;
  molPendingAdd = null;
  document.body.classList.remove("mol-pending-add");
  return true;
}
// 空白点击时，把屏幕位置投到经过相机注视点的平面上。
function molScreenPointToModel(ev) {
  const v = MC.viewer;
  const fallback = molFracToCart([0.5, 0.5, 0.5], MC.cell) || { x: 0, y: 0, z: 0 };
  if (!v || typeof v.screenOffsetToModel !== "function" || !ev) return fallback;
  try {
    const off = v.canvasOffset();
    const canvas = v.getCanvas && v.getCanvas();
    const w = v.WIDTH || (canvas && canvas.clientWidth) || 800;
    const h = v.HEIGHT || (canvas && canvas.clientHeight) || 600;
    const d = v.screenOffsetToModel(ev.clientX - off.left - w / 2, ev.clientY - off.top - h / 2);
    // 相机注视点是场景坐标，modelToScreen 会再套 modelGroup 变换；
    // 先换回模型坐标，再叠加屏幕位移，才能让环落在鼠标点击处。
    const look = v.lookingAt || { x: 0, y: 0, z: 0 };
    const mp = v.modelGroup && v.modelGroup.position;
    const ref = mp ? { x: look.x - mp.x, y: look.y - mp.y, z: look.z - mp.z } : fallback;
    return { x: ref.x + d.x, y: ref.y + d.y, z: ref.z + d.z };
  } catch (err) { return fallback; }
}
function molApplyPendingAddAt(ev) {
  const pending = molPendingAdd;
  if (!pending) return false;
  const atom = molPickAtomAt(ev);
  if (pending.kind === "bond") {
    if (!atom || !Number.isInteger(atom.index)) {
      toast(tx("请点击原子以添加键和原子"), true, $("molAddBonded"));
      return false;  // 保持连续添加模式，等待下一次点击原子
    }
    // 连续添加：成功后不退出，继续点击其它原子可不断添加，Shift+点击或 Esc 结束。
    return molAddBondedElement([atom.index]);
  }
  molCancelPendingAdd();
  const opts = atom && Number.isInteger(atom.index)
    ? { anchorIndex: atom.index } : { center: molScreenPointToModel(ev) };
  return molAddCarbonRing(pending.size, opts);
}


function molAngleDeg(a, b, c) {
  // 按当前显示的原子坐标直接求夹角，不做周期最小镜像。
  const ba = molVecSub(a, b);
  const bc = molVecSub(c, b);
  const la = molVecLen(ba), lc = molVecLen(bc);
  if (la < 1e-9 || lc < 1e-9) return 0;
  const dot = (ba.x*bc.x + ba.y*bc.y + ba.z*bc.z) / (la*lc);
  return Math.acos(Math.max(-1, Math.min(1, dot))) * 180 / Math.PI;
}

function molSelector(atom) {
  const sel = { index: atom.index };
  if (atom.model !== undefined) sel.model = atom.model;
  if (MC.frames > 0) sel.frame = MC.index;
  return sel;
}
function molSelectorAllFrames(atom) {
  const sel = { index: atom.index };
  if (atom.model !== undefined) sel.model = atom.model;
  return sel;  // 不传 frame：3Dmol 的 setStyle 会应用到当前帧及 frames 中的同一原子。
}

function molClearGraphics() {
  molClearLabels(MC.measureLabels);
  MC.measureLines = [];
  MC.bondHighlightLines = [];
}

function molHasPicks() {
  // 清除按钮只看是否已有标注/选中项，与测量模式开关无关。
  return !!((MC.pickAtoms || []).length || (MC.pickBonds || []).length);
}

// 测量模式开关：只控制左键是否能新增测量拾取；关闭时保留已显示的标注与选中项。
function molSyncMeasureButton() {
  const btn = $("molMeasureToggle");
  if (!btn) return;
  MC.measureMode = !!MC.measureMode;
  const on = MC.measureMode;
  btn.classList.toggle("active", on);
  btn.setAttribute("aria-pressed", on ? "true" : "false");
  const label = on ? "测量模式（已开启）" : "测量模式";
  btn.title = tx(label);
  btn.setAttribute("aria-label", btn.title);
}

function molClearMeasure(skipRender) {
  molClearGraphics();
  MC.pickAtoms = [];
  MC.pickBonds = [];
  molSyncClearButton();
  if (!skipRender && MC.viewer) MC.viewer.render();
  if (!skipRender) molMarkViewDirty();
}

function molAddPickLabel(pos, text) {
  if (!MC.viewer) return;
  try {
    const label = molAddLabel(MC.viewer, text, {
      position: pos, inFront: true, showBackground: false,
      fontColor: molMeasureStyle.fontColor, fontSize: molMeasureStyle.fontSize,
      font: molMeasureStyle.fontFamily || MOL_FONT_FAMILIES[0].value,
      borderThickness: 0
    });
    if (label) MC.measureLabels.push(label);
  } catch (err) { /* 忽略标签失败 */ }
}

function molAddPickLine(start, end) {
  if (!MC.viewer) return;
  MC.measureLines.push({
    start: start, end: end, radius: molMeasureStyle.lineRadius,
    color: molMeasureStyle.lineColor,
    dashed: !!molMeasureStyle.lineDashed,
    dashLength: molMeasureStyle.lineDashLength, gapLength: molMeasureStyle.lineGapLength,
    pattern: molMeasureDashPattern(molMeasureStyle.lineDashPattern)
  });
}

// 选中的键用亮黄色粗线高亮；隐藏（键级 0）的键仍保留选中标记，方便改回。
function molAddBondHighlightLine(start, end, key) {
  if (!MC.viewer) return;
  MC.bondHighlightLines.push({
    start: start, end: end, key: key, radius: 0.075, color: "#ffcc00",
    // 选中键的高亮属于交互反馈，需始终可见：不参与 3D 深度遮挡剔除。
    // 周期结构中重合原子会产生完全重叠的键，且短键会被大原子球整体挡住，
    // 若沿用测量线的遮挡逻辑，这些键即使选中也不显示黄线。
    noOcclude: true,
    dashed: false, dashLength: 0.35, gapLength: 0.15
  });
}
// 测量样式改动后即时重绘（保留选中原子，不清空）。
function molRedrawMeasure() {
  molDrawMeasure();
}

function molSyncClearButton() {
  const clear = $("molPickClear");
  if (clear) clear.disabled = !molHasPicks();
}

function molDrawMeasure() {
  molClearGraphics();
  const atoms = MC.pickAtoms || [];
  const bonds = MC.pickBonds || [];
  // 测量模式只限制新的左键拾取；已有标注在关闭模式后仍继续显示与重绘。
  if (!MC.viewer) { molSyncClearButton(); return; }
  if (!atoms.length && !bonds.length) {
    // 标注清空后也要重绘一次，否则线条覆盖层上残留上一次的高亮/测量线。
    molSyncClearButton();
    molSyncViewOverlays();
    return;
  }
  // 元素名标在原子上方；选中的原子持续累加，直到点“清除选中”才全部消失。
  atoms.forEach(function (atom) {
    const p = molAtomPos(atom);
    const elem = String((atom && (atom.elem || atom.atom)) || "");
    molAddPickLabel({ x: p.x, y: p.y + 0.18, z: p.z }, elem);
  });
  // 相邻选中原子之间画细虚线并标距离。用当前显示坐标直接计算，不取镜像。
  for (let i = 0; i + 1 < atoms.length; i++) {
    const start = molAtomPos(atoms[i]);
    const vec = molVecSub(atoms[i+1], atoms[i]);
    const end = molVecAdd(start, vec);
    molAddPickLine(start, end);
    molAddPickLabel(molVecMid(start, end), molVecLen(vec).toFixed(3) + " Å");
  }
  // 每三个相邻选中原子以中间原子为顶点标角度。
  for (let i = 0; i + 2 < atoms.length; i++) {
    const b = molAtomPos(atoms[i+1]);
    const ba = molVecSub(atoms[i], atoms[i+1]);
    const bc = molVecSub(atoms[i+2], atoms[i+1]);
    const la = molVecLen(ba), lc = molVecLen(bc);
    const bis = { x: ba.x/la + bc.x/lc, y: ba.y/la + bc.y/lc, z: ba.z/la + bc.z/lc };
    const lb = molVecLen(bis);
    if (lb < 1e-6) { bis.x = 0; bis.y = 1; bis.z = 0; }
    else { bis.x /= lb; bis.y /= lb; bis.z /= lb; }
    molAddPickLabel(molVecAdd(b, { x: bis.x*0.55, y: bis.y*0.55, z: bis.z*0.55 }),
      molAngleDeg(atoms[i], atoms[i+1], atoms[i+2]).toFixed(1) + "°");
  }
  // 左键选中的键：每条都标出键长，可同时显示多条；重复点同一键才取消该条。
  // 用 model/index 取当前帧原子，轨迹切帧后 molRefreshPicksForFrame 重绘时长度会跟着更新。
  bonds.forEach(function (b) {
    const low = molFindAtomByIndex(b.model, b.a);
    const other = molFindAtomByIndex(b.model, b.b);
    if (low && other) {
      const start = molAtomPos(low);
      const vec = molVecSub(other, low);
      const end = molVecAdd(start, vec);
      molAddBondHighlightLine(start, end, molBondKey(b));
      if (MC.measureMode) {
        molAddPickLine(start, end);
        molAddPickLabel(molVecMid(start, end), molVecLen(vec).toFixed(3) + " Å");
      }
    }
  });
  molSyncClearButton();
  MC.viewer.render();
}

function molColorHex(atom) {
  const sphere = atom && atom.style && atom.style.sphere;
  const color = sphere && sphere.color;
  if (typeof color === "number") return "#" + ("000000" + color.toString(16)).slice(-6);
  if (typeof color === "string" && color.charAt(0) === "#") return color.slice(0, 7);
  return molDefaultColor(atom && atom.elem);
}

function molClosePickPops() {
  const panel = $("molPickPanel");
  if (!panel) return;
  panel.querySelectorAll(".mol-pick-pop.show").forEach(function (p) { p.classList.remove("show"); });
  panel.querySelectorAll(".mol-pick-num-btn.active").forEach(function (b) { b.classList.remove("active"); });
}

// 3Dmol 的 targetedObjects 返回的是射线命中对象，真正的原子在 .clickable 上；
// 回调与测试夹具里传入的则直接是原子本身，这里统一取出可用原子。
function molResolveAtom(hit) {
  if (!hit) return null;
  const inner = hit.clickable;
  if (inner && typeof inner === "object" && typeof inner.index === "number") return inner;
  return typeof hit.index === "number" ? hit : null;
}

function molHidePickPanel() {
  const panel = $("molPickPanel");
  if (panel) panel.classList.add("hidden");
  document.querySelectorAll(".mol-color-panel").forEach(function (p) { p.classList.add("hidden"); });
  molClosePickPops();
  MC.styleAtom = null;
  MC.styleBond = null;
  MC.pickMode = "atom";
}

function molNumValue(id, fallback, lo, hi) {
  const el = $(id);
  const v = Number(el && el.value);
  return isFinite(v) ? Math.min(hi, Math.max(lo, v)) : fallback;
}

function molSyncNumButton(id, value) {
  const range = $(id + "Range");
  if (range) range.value = String(value);
}

function molSetNumInputs(id, value) {
  const num = $(id);
  if (num) num.value = String(value);
  molSyncNumButton(id, value);
}

function molToggleNumPop(id, btn) {
  const pop = $(id + "Pop");
  const wasOpen = !!pop && pop.classList.contains("show");
  molClosePickPops();
  if (pop && !wasOpen) {
    pop.classList.add("show");
    if (btn) btn.classList.add("active");
  }
}

function molPositionPickPanel(ev, panel) {
  const win = $("molView") && $("molView").querySelector(".mol-win");
  if (!win) return;
  const rect = win.getBoundingClientRect();
  const cx = ev && typeof ev.clientX === "number" ? ev.clientX : rect.left + rect.width/2;
  const cy = ev && typeof ev.clientY === "number" ? ev.clientY : rect.top + rect.height/2;
  const w = panel.offsetWidth || 248;
  const h = panel.offsetHeight || 210;
  panel.style.left = Math.max(8, Math.min(cx - rect.left + 8, rect.width - w - 8)) + "px";
  // 顶部预留 132px，保证第一行数字框的小三角滑杆能在按钮上方完整弹出。
  panel.style.top = Math.max(132, Math.min(cy - rect.top + 8, rect.height - h - 8)) + "px";
}

// 颜色控件增强：在原色块下方加一排常用色板，色块数量随弹窗宽度调整。
const MOL_COMMON_COLORS = [
  "#e0553d", "#f2a33c", "#f2d649", "#17a06b", "#00a1d6", "#3b57d1",
  "#8a45b5", "#e45a9a", "#8b5a2b", "#9aa5b1", "#000000", "#ffffff"
];
const MOL_SWATCH_SIZE = 15;
const MOL_SWATCH_GAP = 4;
function molLayoutColorSwatches() {
  const panel = $("molPickPanel");
  if (!panel) return;
  const inner = Math.max(0, (panel.clientWidth || 248) - 24);
  const count = Math.max(2, Math.min(MOL_COMMON_COLORS.length,
    Math.floor((inner + MOL_SWATCH_GAP) / (MOL_SWATCH_SIZE + MOL_SWATCH_GAP))));
  const last = MOL_COMMON_COLORS.length - 1;
  panel.querySelectorAll(".mol-color-swatches").forEach(function (box) {
    const all = Array.from(box.querySelectorAll(".mol-color-swatch"));
    const visible = [];
    for (let i = 0; i < count; i++) visible.push(all[Math.round(i * last / Math.max(1, count - 1))]);
    all.forEach(function (b) { b.classList.add("hidden"); });
    visible.forEach(function (b) { if (b) b.classList.remove("hidden"); });
  });
}
// 颜色格式互转：自定义取色面板用 RGB / HSL / HEX 三种紧凑输入。
function molHexToRgb(hex) {
  const h = molHexColor(hex).replace("#", "");
  return {
    r: parseInt(h.slice(0, 2), 16) || 0,
    g: parseInt(h.slice(2, 4), 16) || 0,
    b: parseInt(h.slice(4, 6), 16) || 0
  };
}
function molRgbToHex(r, g, b) {
  const part = function (v) {
    return ("0" + Math.max(0, Math.min(255, Math.round(Number(v) || 0))).toString(16)).slice(-2);
  };
  return "#" + part(r) + part(g) + part(b);
}
function molRgbToHsl(r, g, b) {
  r = (Number(r) || 0) / 255; g = (Number(g) || 0) / 255; b = (Number(b) || 0) / 255;
  const mx = Math.max(r, g, b), mn = Math.min(r, g, b), d = mx - mn;
  let h = 0, s = 0;
  const l = (mx + mn) / 2;
  if (d > 0) {
    s = l > 0.5 ? d / (2 - mx - mn) : d / (mx + mn);
    if (mx === r) h = (g - b) / d + (g < b ? 6 : 0);
    else if (mx === g) h = (b - r) / d + 2;
    else h = (r - g) / d + 4;
    h *= 60;
  }
  // 内部保留小数精度（显示时再取整），避免低亮度颜色在 RGB→HSL→RGB 往返时明显偏色。
  return { h: h, s: s * 100, l: l * 100 };
}
function molHslToRgb(h, s, l) {
  h = (((Number(h) || 0) % 360) + 360) % 360 / 360;
  s = Math.max(0, Math.min(100, Number(s) || 0)) / 100;
  l = Math.max(0, Math.min(100, Number(l) || 0)) / 100;
  if (!s) { const v = Math.round(l * 255); return { r: v, g: v, b: v }; }
  const q = l < 0.5 ? l * (1 + s) : l + s - l * s;
  const p = 2 * l - q;
  const channel = function (t) {
    if (t < 0) t += 1;
    if (t > 1) t -= 1;
    if (t < 1 / 6) return p + (q - p) * 6 * t;
    if (t < 1 / 2) return q;
    if (t < 2 / 3) return p + (q - p) * (2 / 3 - t) * 6;
    return p;
  };
  return {
    r: Math.round(channel(h + 1 / 3) * 255),
    g: Math.round(channel(h) * 255),
    b: Math.round(channel(h - 1 / 3) * 255)
  };
}

// 用页面内自定义取色面板替换浏览器原生取色器：
// 保留隐藏的 input[type=color] 作为颜色值载体，外部读写 .value 的方式完全不变；
// 点击色块按钮打开面板，“更多设置”里用下拉切换 RGB / HSL / HEX，输入框仅比字符略高。
function molAttachColorEditor(input, apply) {
  if (!input || input.dataset.colorEditor) return;
  input.dataset.colorEditor = "1";
  const row = input.closest(".mol-pick-row");
  if (row) {
    row.classList.add("mol-color-row");
    const main = document.createElement("div");
    main.className = "mol-color-main";
    while (row.firstChild) main.appendChild(row.firstChild);
    row.appendChild(main);
  }

  const open = document.createElement("button");
  open.type = "button";
  open.className = "mol-color-open";
  open.title = tx("选择颜色");
  open.setAttribute("aria-label", tx("选择颜色"));
  if (input.parentNode) input.parentNode.insertBefore(open, input);
  input.type = "hidden";

  const extra = document.createElement("div");
  extra.className = "mol-color-extra";
  const swatchBox = document.createElement("div");
  swatchBox.className = "mol-color-swatches";
  const swatches = MOL_COMMON_COLORS.map(function (hex) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "mol-color-swatch";
    b.style.background = hex;
    b.title = hex.toUpperCase();
    b.setAttribute("aria-label", hex.toUpperCase());
    b.onclick = function () {
      const h = molHexColor(hex);
      input.value = h;
      apply(h);
      sync(h);
    };
    swatchBox.appendChild(b);
    return b;
  });
  extra.appendChild(swatchBox);
  if (row) row.appendChild(extra);

  const panel = document.createElement("div");
  panel.className = "mol-color-panel hidden";

  // 主体：左侧 RGB 色环（按角度调色相），右侧 RGB/HSL/HEX 下拉与数值输入框。
  const body = document.createElement("div");
  body.className = "mol-color-body";
  const wheel = document.createElement("div");
  wheel.className = "mol-color-wheel";
  wheel.title = tx("色相环");
  wheel.setAttribute("role", "slider");
  wheel.setAttribute("aria-label", tx("色相环"));
  wheel.setAttribute("aria-valuemin", "0");
  wheel.setAttribute("aria-valuemax", "360");
  const wheelDot = document.createElement("span");
  wheelDot.className = "mol-color-wheel-dot";
  wheel.appendChild(wheelDot);

  // 屏幕取色按钮：吸管图标，放在面板左上角；直接挂在 body 上，避免色环的指针捕获吞掉 click。
  const picker = document.createElement("button");
  picker.type = "button";
  picker.className = "mol-color-picker";
  picker.innerHTML = "<svg viewBox='0 0 24 24' fill='currentColor' aria-hidden='true'><path d='M20.71 5.63l-2.34-2.34a1 1 0 0 0-1.41 0l-3.12 3.12-1.93-1.91-1.41 1.41 1.42 1.42L3 16.25V21h4.75l8.92-8.92 1.42 1.42 1.41-1.41-1.92-1.93 3.12-3.12a1 1 0 0 0 0-1.41zM6.92 19L5 17.08l8.06-8.06 1.92 1.92L6.92 19z'/></svg>";
  picker.title = tx("屏幕取色");
  picker.setAttribute("aria-label", tx("屏幕取色"));
  picker.addEventListener("pointerdown", function (ev) { ev.stopPropagation(); });
  picker.onclick = function (ev) {
    ev.stopPropagation();
    const EyeDropperCtor = typeof window !== "undefined" ? window.EyeDropper : null;
    if (typeof EyeDropperCtor === "function") {
      const ed = new EyeDropperCtor();
      ed.open().then(function (res) {
        if (!res || !res.sRGBHex) return;
        const h = molHexColor(res.sRGBHex);
        input.value = h;
        apply(h);
        sync(h);
      }).catch(function () { /* 用户取消取色，保持原色 */ });
      return;
    }
    // 浏览器不支持 EyeDropper 时回退到原生取色器（同样带屏幕吸管入口）。
    const native = document.createElement("input");
    native.type = "color";
    native.value = molHexColor(input.value);
    native.style.cssText = "position:fixed;left:-9999px;top:0;opacity:0;";
    const cleanup = function () { if (native.parentNode) native.parentNode.removeChild(native); };
    native.addEventListener("change", function () {
      const h = molHexColor(this.value);
      input.value = h;
      apply(h);
      sync(h);
      cleanup();
    });
    native.addEventListener("blur", cleanup);
    if (document.body) document.body.appendChild(native);
    native.click();
  };
  body.appendChild(picker);
  body.appendChild(wheel);

  const fields = document.createElement("div");
  fields.className = "mol-color-fields";
  const modeSel = document.createElement("select");
  modeSel.setAttribute("aria-label", tx("颜色模式"));
  [{ key: "rgb", label: "RGB" }, { key: "hsl", label: "HSL" }, { key: "hex", label: "HEX" }].forEach(function (o) {
    const opt = document.createElement("option");
    opt.value = o.key;
    opt.textContent = o.label;
    modeSel.appendChild(opt);
  });
  fields.appendChild(modeSel);
  const values = document.createElement("div");
  values.className = "mol-color-values";
  fields.appendChild(values);
  body.appendChild(fields);
  panel.appendChild(body);
  if (row) row.appendChild(panel);

  let mode = "rgb";
  let inputs = [];
  let hue = 0;

  function refreshFields(hex) {
    const h = molHexColor(hex);
    if (mode === "rgb") {
      const rgb = molHexToRgb(h);
      ["r", "g", "b"].forEach(function (k, i) {
        if (inputs[i] && document.activeElement !== inputs[i]) inputs[i].value = String(rgb[k]);
      });
    } else if (mode === "hsl") {
      const rgb = molHexToRgb(h);
      const hsl = molRgbToHsl(rgb.r, rgb.g, rgb.b);
      ["h", "s", "l"].forEach(function (k, i) {
        if (inputs[i] && document.activeElement !== inputs[i]) inputs[i].value = String(Math.round(hsl[k]));
      });
    } else if (inputs[0] && document.activeElement !== inputs[0]) {
      inputs[0].value = h;
    }
  }
  function buildFields(hex) {
    while (values.firstChild) values.removeChild(values.firstChild);
    inputs = [];
    const rgb = molHexToRgb(hex);
    const hsl = molRgbToHsl(rgb.r, rgb.g, rgb.b);
    const defs = mode === "rgb"
      ? [{ k: "r", v: rgb.r, min: 0, max: 255, step: 1 },
         { k: "g", v: rgb.g, min: 0, max: 255, step: 1 },
         { k: "b", v: rgb.b, min: 0, max: 255, step: 1 }]
        : mode === "hsl"
          ? [{ k: "h", v: Math.round(hsl.h), min: 0, max: 360, step: 1 },
             { k: "s", v: Math.round(hsl.s), min: 0, max: 100, step: 1 },
             { k: "l", v: Math.round(hsl.l), min: 0, max: 100, step: 1 }]
        : [{ k: "hex", v: molHexColor(hex) }];
    defs.forEach(function (d) {
      const row = document.createElement("div");
      row.className = "mol-color-value-row";
      const label = document.createElement("span");
      label.className = "mol-color-value-label";
      label.textContent = d.k.toUpperCase() + ":";
      const el = document.createElement("input");
      el.type = d.k === "hex" ? "text" : "number";
      if (d.min !== undefined) { el.min = String(d.min); el.max = String(d.max); el.step = String(d.step); }
      if (d.k === "hex") el.className = "mol-color-hex";
      el.value = String(d.v);
      el.setAttribute("aria-label", d.k.toUpperCase());
      el.oninput = function () {
        let next = input.value;
        if (mode === "rgb") {
          const cur = molHexToRgb(input.value);
          cur[d.k] = Math.max(0, Math.min(255, Number(this.value) || 0));
          next = molRgbToHex(cur.r, cur.g, cur.b);
        } else if (mode === "hsl") {
          const rgbNow = molHexToRgb(input.value);
          const cur = molRgbToHsl(rgbNow.r, rgbNow.g, rgbNow.b);
          cur[d.k] = Number(this.value) || 0;
          const out = molHslToRgb(cur.h, cur.s, cur.l);
          next = molRgbToHex(out.r, out.g, out.b);
        } else {
          const raw = String(this.value).trim();
          const candidate = raw.charAt(0) === "#" ? raw : "#" + raw;
          if (!/^#[0-9a-f]{6}$/i.test(candidate)) return;
          next = molHexColor(candidate);
        }
        input.value = next;
        apply(next);
        sync(next);
      };
      row.appendChild(label);
      row.appendChild(el);
      values.appendChild(row);
      inputs.push(el);
    });
  }
  // 色环指示点跟随当前色相；hue 为数值（不再有滑杆 DOM），360 与 0 都是红色。
  function syncHueVisual() {
    const hv = Math.round(hue) || 0;
    wheel.setAttribute("aria-valuenow", String(hv));
    const rad = (hv - 90) * Math.PI / 180;
    const rect = wheel.getBoundingClientRect ? wheel.getBoundingClientRect() : null;
    const size = (rect && rect.width) || wheel.clientWidth || 64;
    const r = size * 0.36;  // 环带中点：外半径 0.5、内半径 0.22（inset 28%）
    wheelDot.style.transform = "translate(" + (r * Math.cos(rad)).toFixed(2) + "px," + (r * Math.sin(rad)).toFixed(2) + "px)";
  }
  function sync(hex, keepHue) {
    const h = molHexColor(hex);
    swatches.forEach(function (b, i) {
      b.classList.toggle("active", MOL_COMMON_COLORS[i].toLowerCase() === h.toLowerCase());
    });
    open.style.background = h;
    open.disabled = !!input.disabled;
    const rgb = molHexToRgb(h);
    const hsl = molRgbToHsl(rgb.r, rgb.g, rgb.b);
    if (!keepHue) hue = Math.round(hsl.h);
    syncHueVisual();
    refreshFields(h);
  }
  function setMode(next) {
    mode = next;
    modeSel.value = next;
    fields.classList.toggle("mol-color-hex-mode", next === "hex");
    buildFields(input.value);
  }
  modeSel.onchange = function () { setMode(this.value); };
  function applyHue(deg) {
    hue = deg;
    const rgb = molHexToRgb(input.value);
    const hsl = molRgbToHsl(rgb.r, rgb.g, rgb.b);
    hsl.h = deg;
    const out = molHslToRgb(hsl.h, hsl.s, hsl.l);
    const next = molRgbToHex(out.r, out.g, out.b);
    input.value = next;
    apply(next);
    sync(next, true);
  }
  // 色环：指针在环上的角度即色相（12 点方向为 0°，顺时针递增），点击与拖动均生效。
  function wheelHueAt(ev) {
    const rect = wheel.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const cx = rect.left + rect.width / 2, cy = rect.top + rect.height / 2;
    let deg = Math.atan2(ev.clientY - cy, ev.clientX - cx) * 180 / Math.PI + 90;
    deg = ((deg % 360) + 360) % 360;
    const val = Math.round(deg) % 360;
    applyHue(val);
  }
  wheel.addEventListener("pointerdown", function (ev) {
    ev.preventDefault(); ev.stopPropagation();
    if (wheel.setPointerCapture) { try { wheel.setPointerCapture(ev.pointerId); } catch (e) {} }
    wheelHueAt(ev);
  });
  wheel.addEventListener("pointermove", function (ev) {
    if (!(ev.buttons & 1)) return;
    ev.preventDefault(); ev.stopPropagation();
    wheelHueAt(ev);
  });
  wheel.addEventListener("pointerup", function (ev) { ev.stopPropagation(); });
  open.onclick = function (ev) {
    ev.stopPropagation();
    if (open.disabled) return;
    const wasOpen = !panel.classList.contains("hidden");
    document.querySelectorAll(".mol-color-panel").forEach(function (p) { p.classList.add("hidden"); });
    if (!wasOpen) {
      setMode(modeSel.value);
      panel.classList.remove("hidden");
    }
  };
  input._molColorSync = sync;
  buildFields(input.value);
  sync(input.value);
  molLayoutColorSwatches();
}

// 晶格范围 A/B/C 内联在同一行。
function molMakeInlineNumberRow(fields, kind) {
  const wrap = document.createElement("div");
  wrap.className = "mol-cell-repeat";
  const title = document.createElement("div");
  title.className = "mol-cell-repeat-title";
  title.textContent = tx("范围");
  wrap.appendChild(title);
  const row = document.createElement("div");
  row.className = "mol-pick-row mol-cell-repeat-row";
  fields.forEach(function (f, i) {
    const item = document.createElement("label");
    item.className = "mol-cell-repeat-item";
    item.textContent = "ABC".charAt(i) + " ";
    const input = document.createElement("input");
    input.type = "number";
    input.id = f.id;
    input.min = String(f.min);
    input.max = String(f.max);
    input.step = String(f.step);
    input.value = String(f.get());
    input.setAttribute("aria-label", tx(f.label));
    input.oninput = function () { molApplyStyleNumber(f, this.value, false); };
    item.appendChild(input);
    row.appendChild(item);
  });
  wrap.appendChild(row);
  return wrap;
}

// 按字段类型生成一行控件；数值框右侧的小三角按钮上方弹出滑杆。
function molMakeStyleRow(f) {
  const row = document.createElement("div");
  row.className = "mol-pick-row";
  const label = document.createElement("span");
  label.textContent = tx(f.label);
  row.appendChild(label);
  const input = document.createElement("input");
  input.id = f.id;
  input.setAttribute("aria-label", tx(f.label));
  if (f.type === "bool") {
    input.type = "checkbox";
    input.checked = !!f.get();
    input.onchange = function () { f.set(this.checked); molMarkViewDirty(); };
    row.appendChild(input);
    return row;
  }
  if (f.type === "color") {
    input.type = "color";
    input.value = molHexColor(f.get());
    input.oninput = function () { f.set(this.value); molMarkViewDirty(); };
    row.appendChild(input);
    molAttachColorEditor(input, function (v) { f.set(v); molMarkViewDirty(); });
    return row;
  }
  if (f.type === "select") {
    const sel = document.createElement("select");
    sel.id = f.id;
    sel.setAttribute("aria-label", tx(f.label));
    (f.options || []).forEach(function (o) {
      const opt = document.createElement("option");
      opt.value = o.value !== undefined ? o.value : o.key;
      opt.textContent = tx(o.label);
      sel.appendChild(opt);
    });
    sel.value = String(f.get());
    sel.onchange = function () { f.set(this.value); molMarkViewDirty(); };
    row.appendChild(sel);
    return row;
  }
  if (f.type === "font") {
    const sel = document.createElement("select");
    sel.id = f.id;
    sel.setAttribute("aria-label", tx(f.label));
    (f.options || MOL_LABEL_FONTS).forEach(function (o) {
      const opt = document.createElement("option");
      opt.value = o.value;
      opt.textContent = tx(o.label);
      sel.appendChild(opt);
    });
    sel.value = f.get();
    sel.onchange = function () { f.set(this.value); molMarkViewDirty(); };
    row.appendChild(sel);
    return row;
  }
  input.type = "number";
  input.min = String(f.min);
  input.max = String(f.max);
  input.step = String(f.step);
  input.value = String(f.get());
  input.oninput = function () { molApplyStyleNumber(f, this.value, false); };
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = "mol-pick-num-btn";
  btn.id = f.id + "Btn";
  btn.textContent = "▼";
  btn.title = tx("调节") + tx(f.label);
  btn.setAttribute("aria-haspopup", "true");
  btn.onclick = function () { molToggleNumPop(f.id, this); };
  const pop = document.createElement("div");
  pop.className = "mol-pick-pop";
  pop.id = f.id + "Pop";
  const range = document.createElement("input");
  range.type = "range";
  range.id = f.id + "Range";
  range.min = String(f.min);
  range.max = String(f.max);
  range.step = String(f.step);
  range.value = String(f.get());
  range.setAttribute("aria-label", tx(f.label) + tx("滑杆"));
  range.oninput = function () { molApplyStyleNumber(f, this.value, true); };
  pop.appendChild(range);
  row.appendChild(input);
  row.appendChild(btn);
  row.appendChild(pop);
  return row;
}

function molApplyStyleNumber(f, raw, fromRange) {
  let v = Number(raw);
  if (!isFinite(v)) v = f.get();
  v = Math.min(f.max, Math.max(f.min, v));
  const num = $(f.id);
  if (fromRange && num) num.value = String(v);
  molSyncNumButton(f.id, v);
  f.set(v);
  molMarkViewDirty();
}

function molBuildStylePanel(mode) {
  mode = mode === "axis" ? "axis" : (mode === "iso" ? "iso" : "global");
  const box = $("molPickStyleBox");
  if (!box || box.dataset.mode === mode) return;
  box.dataset.mode = mode;
  box.innerHTML = "";
  // 空白右键：外观 + 键 + 晶格 + 测量；坐标轴区域右键：坐标轴 + 轴颜色；
  // 等值面右键/长按：透明度 + 正值（输入框/滑杆）+ 正值颜色 + 负值（输入框/滑杆）+ 负值颜色。
  const groups = MOL_STYLE_GROUPS.filter(function (g) {
    if (mode === "axis") return g.key === "axis" || g.key === "axisColor";
    if (mode === "iso") return g.key === "iso";
    return g.key === "bond" || g.key === "bonds" || g.key === "cell" || g.key === "measure";
  });
  // 只有一个分组时标签按钮没有切换作用（如“等值面设置”），直接不渲染整条标签栏。
  if (groups.length > 1) {
    const tabs = document.createElement("div");
    tabs.className = "mol-pick-tabs";
    groups.forEach(function (g, gi) {
      const tab = document.createElement("button");
      tab.type = "button";
      tab.textContent = tx(g.label);
      if (gi === 0) tab.classList.add("active");
      tab.onclick = function () {
        tabs.querySelectorAll("button").forEach(function (b) { b.classList.remove("active"); });
        tab.classList.add("active");
        groups.forEach(function (gg) {
          const el = $("molPickGroup-" + gg.key);
          if (el) el.classList.toggle("hidden", gg.key !== g.key);
        });
      };
      tabs.appendChild(tab);
    });
    box.appendChild(tabs);
  }
  groups.forEach(function (g, gi) {
    const group = document.createElement("div");
    group.className = "mol-pick-group" + (gi ? " hidden" : "");
    group.id = "molPickGroup-" + g.key;
    // 按字段声明顺序插入控件；每组内联行在该组第一个 inline 字段的位置插入一次。
    const doneInline = {};
    g.fields.forEach(function (f) {
      if (f.inline) {
        if (!doneInline[f.inline]) {
          doneInline[f.inline] = true;
          group.appendChild(molMakeInlineNumberRow(g.fields.filter(function (x) {
            return x.inline === f.inline;
          }), f.inline));
        }
        return;
      }
      group.appendChild(molMakeStyleRow(f));
    });
    box.appendChild(group);
  });
}

// 密度切换会改变正/负等值面的量程；弹窗复用同一 DOM，需同步刷新 number/range 的 min/max/step。
// 放在 molSyncStyleFields 开头，保证每次打开“等值面设置”时量程都是当前密度数据的范围。
function molSyncIsoRanges() {
  const iso = MOL_STYLE_GROUPS.find(function (g) { return g.key === "iso"; });
  if (!iso) return;
  iso.fields.forEach(function (f) {
    if (f.min === undefined) return;
    ["", "Range"].forEach(function (suffix) {
      const el = $(f.id + suffix);
      if (!el) return;
      el.min = String(f.min);
      el.max = String(f.max);
      el.step = String(f.step);
    });
  });
}
// 条件字段（如“虚线样式”）只在依赖选项开启时显示整行。
function molSyncStyleVisibility() {
  MOL_STYLE_FIELDS.forEach(function (f) {
    if (!f.visibleWhen) return;
    const el = $(f.id);
    if (!el) return;
    const row = el.closest(".mol-pick-row");
    if (row) row.classList.toggle("hidden", !f.visibleWhen());
  });
}

function molSyncStyleFields() {
  molSyncIsoRanges();
  MOL_STYLE_FIELDS.forEach(function (f) {
    const el = $(f.id);
    if (!el) return;
    const v = f.get();
    if (f.type === "bool") el.checked = !!v;
    else if (f.type === "color") {
      el.value = molHexColor(v);
      if (f.key === "BondColor") {
        el.disabled = !molBondColor;
        const row = el.closest(".mol-pick-row");
        if (row) row.classList.toggle("hidden", !molBondColor);
        const sw = row && row.querySelector(".mol-color-swatches");
        if (sw) sw.classList.toggle("hidden", !molBondColor);
      }
      if (el._molColorSync) el._molColorSync(el.value);
    }
    else if (f.type === "select" || f.type === "font") el.value = String(v);
    else molSetNumInputs(f.id, v);
  });
  molSyncStyleVisibility();
}

function molOpenPickPanel(atom, ev) {
  atom = molResolveAtom(atom);
  if (!atom) { molOpenStylePanel(ev); return; }
  MC.styleAtom = atom;
  MC.styleBond = null;
  MC.pickMode = "atom";
  const panel = $("molPickPanel");
  if (!panel) return;
  const title = $("molPickTitle");
  if (title) title.textContent = tx("原子样式");
  panel.setAttribute("aria-label", tx("原子样式"));
  const colorRow = $("molPickColorRow"), sizeRow = $("molPickSizeRow"), styleBox = $("molPickStyleBox");
  if (colorRow) colorRow.classList.remove("hidden");
  if (sizeRow) sizeRow.classList.remove("hidden");
  if (styleBox) styleBox.classList.add("hidden");
  const color = $("molPickColor");
  const sphere = atom && atom.style && atom.style.sphere;
  const sizeValue = sphere && typeof sphere.radius === "number" ? sphere.radius : (sphere && sphere.scale);
  if (color) { color.value = molColorHex(atom); if (color._molColorSync) color._molColorSync(color.value); }
  molSetNumInputs("molPickSize",
    Math.min(0.8, Math.max(0.05, Number(sizeValue) || molDefaultRadius(atom && atom.elem))));
  panel.classList.remove("hidden");
  molPositionPickPanel(ev, panel);
  molLayoutColorSwatches();
}

function molOpenStylePanel(ev, mode) {
  MC.styleAtom = null;
  MC.styleBond = null;
  MC.pickMode = mode === "iso" ? "iso" : (mode === "axis" ? "axis" : "global");
  const isAxis = mode === "axis";
  const isIso = mode === "iso";
  const panelTitle = isAxis ? "坐标轴设置" : (isIso ? "等值面设置" : "样式设置");
  const panel = $("molPickPanel");
  if (!panel) return;
  const title = $("molPickTitle");
  if (title) title.textContent = tx(panelTitle);
  panel.setAttribute("aria-label", tx(panelTitle));
  const colorRow = $("molPickColorRow"), sizeRow = $("molPickSizeRow"), styleBox = $("molPickStyleBox");
  if (colorRow) colorRow.classList.add("hidden");
  if (sizeRow) sizeRow.classList.add("hidden");
  if (styleBox) styleBox.classList.remove("hidden");
  molBuildStylePanel(isAxis ? "axis" : (isIso ? "iso" : "global"));
  molSyncStyleFields();
  panel.classList.remove("hidden");
  molPositionPickPanel(ev, panel);
  molLayoutColorSwatches();
}

function molApplyAtomStyle() {
  const atom = molResolveAtom(MC.styleAtom);
  if (!atom || !MC.viewer) return;
  const colorEl = $("molPickColor");
  const radius = molNumValue("molPickSize", molDefaultRadius(atom.elem), 0.05, 0.8);
  const color = colorEl ? colorEl.value : molDefaultColor(atom.elem);
  molSyncNumButton("molPickSize", radius);
  MC.viewer.addStyle(molSelectorAllFrames(atom), { sphere: { color: color, radius: radius } });
  molRedrawSupercell();
  MC.viewer.render();
  MC.atomStyles[molAtomKey(atom)] = { model: atom.model, index: atom.index, elem: atom.elem, color: color, radius: radius };
  molMarkViewDirty();
}

function molResetAtomStyle() {
  const atom = molResolveAtom(MC.styleAtom);
  if (!atom || !MC.viewer) return;
  const color = molDefaultColor(atom.elem);
  const radius = molDefaultRadius(atom.elem);
  MC.viewer.addStyle(molSelectorAllFrames(atom), {
    sphere: { color: color, radius: radius }
  });
  const colorEl = $("molPickColor");
  if (colorEl) { colorEl.value = color; if (colorEl._molColorSync) colorEl._molColorSync(color); }
  molSetNumInputs("molPickSize", radius);
  delete MC.atomStyles[molAtomKey(atom)];
  molRedrawSupercell();
  MC.viewer.render();
  molMarkViewDirty();
}

// 键设置：全局“键”设置优先；改动全局键级/键粗/颜色会清掉逐键覆盖。
// 3Dmol 在 addStyle 时会清空 molObj，仅改 atom.bondStyles 后 render 不会重建键几何，
// 所以每次样式变化都重新 addStyle 一次，确保实时生效。
function molApplyBondRadius() {
  molApplyBondStyles();
}
// 全局键设置优先：改动“键”里的键粗/颜色/样式时清掉所有逐键覆盖。
// 拾取圆柱半径也随全局键粗重建，之后全局设置自然作用于每条键。
function molClearBondOverrides() {
  if (!MC.bondStyles || !Object.keys(MC.bondStyles).length) return;
  MC.bondStyles = {};
  molRebuildBondPickShapes();
}

// 「外观」的显示开关：用 addStyle 给全部原子叠加 hidden，3Dmol 的 setStyle
// 用 Object.assign 合并，单独设置过的原子颜色/半径会被保留，只切换 hidden 位。
function molApplyVisibility() {
  if (!MC.viewer) return;
  MC.viewer.addStyle({}, {
    sphere: { hidden: !molAtomsVisible },
    stick: { hidden: !molBondsVisible }
  });
  molRedrawSupercell();
  MC.viewer.render();
}

// ---- 单键样式：右键键拾取 + 键级/键粗/颜色 ----
function molBondKey(bond) {
  return String(bond && bond.model) + ":" + String(bond && bond.a) + ":" + String(bond && bond.b);
}
function molViewerModels() {
  if (!MC.viewer) return [];
  if (Array.isArray(MC.viewer.models)) return MC.viewer.models;
  if (MC.viewer.getModels) {
    try { const list = MC.viewer.getModels(); if (Array.isArray(list)) return list; } catch (err) { /* 忽略 */ }
  }
  const m = MC.viewer.models;
  if (m && Array.isArray(m.atoms)) return [m];
  if (m && Array.isArray(m.models)) return m.models;
  return [];
}
function molFindAtomByIndex(model, index) {
  if (!MC.viewer) return null;
  if (MC.viewer.selectedAtoms) {
    try {
      const sel = { index: index };
      if (model !== undefined) sel.model = model;
      const hits = MC.viewer.selectedAtoms(sel);
      if (hits && hits.length) return hits[0];
    } catch (err) { /* 回退到 models 遍历 */ }
  }
  const models = molViewerModels();
  for (let i = 0; i < models.length; i++) {
    const m = models[i];
    const id = m.getID ? m.getID() : m.id;
    if (model !== undefined && id !== model) continue;
    const atoms = m.atoms || [];
    for (let j = 0; j < atoms.length; j++) if (atoms[j].index === index) return atoms[j];
  }
  return null;
}
function molBondStyle(bond) {
  const key = molBondKey(bond);
  if (!MC.bondStyles[key]) {
    MC.bondStyles[key] = { model: bond.model, a: bond.a, b: bond.b };
  }
  return MC.bondStyles[key];
}
// 3Dmol 的低连通原子键端会画 ROUND 端帽（capDrawn 参数为 2）。虚线键用 1.5
// 键级触发，因此端帽会变成原子位置的小球。原子本身已有球体，端帽多余；
// 每次 render 前把所有帧的原子标为已画端帽，让 drawBondSticks 跳过它。
// 只影响键端装饰，不改变键线、颜色、拾取圆柱或原子球体。
function molSuppressBondCaps() {
  molViewerModels().forEach(function (m) {
    const groups = [];
    if (Array.isArray(m.atoms)) groups.push(m.atoms);
    if (Array.isArray(m.frames)) {
      m.frames.forEach(function (atoms) { if (Array.isArray(atoms)) groups.push(atoms); });
    }
    groups.forEach(function (atoms) {
      atoms.forEach(function (atom) { if (atom) atom.capDrawn = true; });
    });
  });
  // 某些路径下 model.atoms 与 selectedAtoms 返回的对象引用不同，双保险。
  if (MC.viewer.selectedAtoms) {
    try {
      (MC.viewer.selectedAtoms({}) || []).forEach(function (atom) {
        if (atom) atom.capDrawn = true;
      });
    } catch (err) { /* 忽略 */ }
  }
}
// 遍历当前模型中所有键（低索引端 → 高索引端）。
function molEachBond(cb, allFrames) {
  molViewerModels().forEach(function (m) {
    const modelId = m.getID ? m.getID() : m.id;
    const groups = (allFrames && m.frames && m.frames.length) ? m.frames : [m.atoms || []];
    groups.forEach(function (atoms) {
      atoms.forEach(function (atom) {
        (atom.bonds || []).forEach(function (j, pos) {
          if (!Number.isInteger(j) || atom.index >= j) return;
          const other = atoms[j] || molFindAtomByIndex(modelId, j);
          if (!other) return;
          cb({ model: modelId, a: atom.index, b: j, pos: pos }, atom, other);
        });
      });
    });
  });
}
// 记录每条键的原始键级；用户设置的“键级”覆盖它，恢复默认时回退到这里。
function molBondBaseOrder(bond, low) {
  const key = molBondKey(bond);
  if (typeof MC.bondBaseOrders[key] === "number") return MC.bondBaseOrders[key];
  const order = low.bondOrder && typeof low.bondOrder[bond.pos] === "number" ? low.bondOrder[bond.pos] : 1;
  MC.bondBaseOrders[key] = order;
  return order;
}
function molCaptureBondBaseOrders() {
  if (!MC.bondBaseOrders) MC.bondBaseOrders = {};
  molEachBond(function (bond, low) { molBondBaseOrder(bond, low); });
}
function molClampBondOrder(v) {
  const n = Number(v);
  if (!isFinite(n)) return null;
  return Math.min(MOL_BOND_ORDER_MAX, Math.max(MOL_BOND_ORDER_MIN, Math.round(n * 2) / 2));
}
// 1.5 等非整数键级由 3Dmol 画成虚线；4 改用 aromaticStyle:"circle"，与此区分。
function molBondIsDashed(order) {
  if (order === null || !isFinite(order)) return false;
  return Math.abs(order - Math.round(order)) > 1e-6;
}
function molElementValence(elem) {
  const e = String(elem || "").trim();
  if (MOL_ELEMENT_VALENCE[e] !== undefined) return MOL_ELEMENT_VALENCE[e];
  // 大小写不敏感兜底（如 "c" → C）。
  const hit = Object.keys(MOL_ELEMENT_VALENCE).find(function (k) {
    return k.toLowerCase() === e.toLowerCase();
  });
  return hit ? MOL_ELEMENT_VALENCE[hit] : 1;
}
// “自动”键级：按两端元素与各自连接原子数推断。优先处理常见的端氧/端硫、
// C≡N、C=C/C≡C，其余按典型价态/配位数估算并四舍五入到 0.5。
function molAutoBondOrder(bond, low, high) {
  if (!low || !high) return 1;
  const ea = String(low.elem || "").trim(), eb = String(high.elem || "").trim();
  const na = Math.max(1, (low.bonds || []).length);
  const nb = Math.max(1, (high.bonds || []).length);
  const centers = ["C", "N", "P", "S", "B"];
  if ((eb === "O" || eb === "S") && nb === 1 && centers.indexOf(ea) >= 0 && na <= 3) return 2;
  if ((ea === "O" || ea === "S") && na === 1 && centers.indexOf(eb) >= 0 && nb <= 3) return 2;
  if ((ea === "C" && eb === "N") || (ea === "N" && eb === "C")) {
    if (na === 1 && nb === 1) return 3;
    if (na <= 2 && nb <= 2) return 2;
  }
  if (ea === "C" && eb === "C") {
    if (na <= 2 && nb <= 2) return 3;
    if (na <= 3 && nb <= 3) return 1.5;
  }
  if (ea === "N" && eb === "N" && na <= 2 && nb <= 2) return 2;
  const order = Math.min(molElementValence(ea) / na, molElementValence(eb) / nb);
  if (order >= 2.75) return 3;
  if (order >= 1.75) return 2;
  if (order >= 1.25) return 1.5;
  return 1;
}
// 返回用户设置的键级（数字或 "auto"）；未单独设置时用全局键级。
function molBondOrderSetting(st) {
  if (st && st.order === "auto") return "auto";
  if (st && typeof st.order === "number") {
    const n = molClampBondOrder(st.order);
    return n === null ? "auto" : n;
  }
  if (!molBondOrderOverride) return "auto";
  const n = molClampBondOrder(molBondOrder);
  return n === null ? 1 : n;
}
function molBondOrderValue(st, bond, low, high) {
  const setting = molBondOrderSetting(st);
  return setting === "auto" ? molAutoBondOrder(bond, low, high) : setting;
}
function molBondStyleMode(st) {
  const setting = molBondOrderSetting(st);
  if (setting === 0) return "none";
  return typeof setting === "number" && molBondIsDashed(setting) ? "dashed" : "solid";
}
function molBondRenderSpec(bond, low, high, baseOrder) {
  const st = MC.bondStyles[molBondKey(bond)];
  const order = molBondOrderValue(st, bond, low, high);
  const effective = molClampBondOrder(order) === null ? baseOrder : molClampBondOrder(order);
  const hidden = effective <= 0;
  // 3Dmol 的 bondStyles 不支持逐键 hidden，但 iswire 会让该键跳过圆柱/球帽渲染；
  // 页面没有开启 line 样式，所以该键完全不可见，拾取仍由自建圆柱负责。
  // 非整数键级会画 ROUND 端帽；端帽由 molSuppressBondCaps() 在 addStyle、
  // 逐键样式写入与 render 前统一关闭，键粗很大、原子隐藏时也不再留下小球。
  const radius = st && typeof st.radius === "number" ? st.radius : molBondRadius;
  const color = st && st.color ? st.color : molBondColor;
  const dashed = !hidden && molBondIsDashed(effective);
  const bs = hidden ? { iswire: true } : { radius: radius };
  if (color && !hidden) { bs.color1 = color; bs.color2 = color; }
  if (dashed) {
    const cfg = { dashLength: MOL_BOND_DASH_LENGTH, gapLength: MOL_BOND_GAP_LENGTH };
    if (color) { cfg.solidColor = color; cfg.dashedColor = color; }
    bs.dashedBondConfig = cfg;
  }
  return { bs: bs, dashed: dashed, order: effective, baseOrder: baseOrder };
}
function molSetBondRender(bond, low, other, spec) {
  // 没有覆盖（默认半径/按元素/键级）时不留 per-bond 样式，让 3Dmol 走原生默认渲染。
  const needOverride = !!spec.bs.iswire || !!spec.bs.color1 ||
    !!spec.bs.dashedBondConfig || spec.bs.radius !== molBondRadius;
  [low, other].forEach(function (atom, i) {
    if (!atom) return;
    // 低连通原子的键端圆球就是 3Dmol 的 ROUND 端帽，直接标记已画。
    atom.capDrawn = true;
    if (!Array.isArray(atom.bonds)) return;
    const pos = atom.bonds.indexOf(i ? bond.a : bond.b);
    if (pos < 0) return;
    if (!needOverride) {
      if (Array.isArray(atom.bondStyles)) delete atom.bondStyles[pos];
    } else {
      if (!Array.isArray(atom.bondStyles)) atom.bondStyles = new Array(atom.bonds.length);
      atom.bondStyles[pos] = spec.bs;
    }
    if (Array.isArray(atom.bondOrder)) atom.bondOrder[pos] = spec.order;
  });
}
// 把所有键（含单键覆盖）的渲染样式刷到模型，并强制 3Dmol 重建键几何。
function molApplyBondStyles() {
  if (!MC.viewer) return;
  molCaptureBondBaseOrders();
  // 逐键渲染参数写进每个帧的原子对象，保证多帧轨迹中同一键样式一致。
  // 若存在键级 4，则全局芳香样式设置为 circle，否则 1.5 与 4 都会画成虚线。
  let aromaticCircle = false;
  molEachBond(function (bond, low, other) {
    const spec = molBondRenderSpec(bond, low, other, molBondBaseOrder(bond, low));
    if (!spec.bs.iswire && spec.order === 4) aromaticCircle = true;
    molSetBondRender(bond, low, other, spec);
  }, true);
  // 关键：addStyle 是 merge（3Dmol setStyle 内部 Object.assign），若“按元素”时
  // 不带 color 键，上次“自定义”写入的 atom.style.stick.color 会残留，键无法恢复按元素着色。
  // 这里始终显式给出 color（无自定义色时为 undefined）以覆盖旧值；
  // dashedBondConfig 每次都是新对象，solidColor/dashedColor 随之被整体替换。
  const stick = { radius: molBondRadius, color: molBondColor || undefined,
    aromaticStyle: aromaticCircle ? "circle" : "dashed",
    dashedBondConfig: { dashLength: MOL_BOND_DASH_LENGTH, gapLength: MOL_BOND_GAP_LENGTH } };
  if (molBondColor) {
    stick.dashedBondConfig.solidColor = molBondColor;
    stick.dashedBondConfig.dashedColor = molBondColor;
  }
  MC.viewer.addStyle({}, { stick: stick });
  molRedrawSupercell();
  MC.viewer.render();
  molMarkViewDirty();
}
function molSetBondOrder(model, a, b, order) {
  [a, b].forEach(function (idx, i) {
    const other = i ? a : b;
    const atom = molFindAtomByIndex(model, idx);
    if (!atom || !Array.isArray(atom.bonds) || !Array.isArray(atom.bondOrder)) return;
    const pos = atom.bonds.indexOf(other);
    if (pos >= 0) atom.bondOrder[pos] = order;
  });
}
function molApplyBondStyle(bond) {
  if (!bond) return;
  molApplyBondStyles();
}
function molResetBondStyle(bond) {
  if (!bond) return;
  delete MC.bondStyles[molBondKey(bond)];
  molApplyBondStyles();
}
function molResetAllBondStyles() {
  MC.bondStyles = {};
  molApplyBondStyles();
}
// Delete：隐藏选中的键，即把键级设为 0；键仍保持选中，便于在面板中改回。
function molHideSelectedBonds() {
  const targets = (MC.pickBonds || []).filter(Boolean);
  if (!targets.length) return false;
  targets.forEach(function (b) { molBondStyle(b).order = 0; });
  molApplyBondStyles();
  molDrawMeasure();
  toast(tx("已隐藏选中的键") + " " + targets.length, false);
  return true;
}
function molClearBondPickShapes() {
  if (MC.viewer && MC.viewer.removeShape) {
    (MC.bondPickShapes || []).forEach(function (entry) {
      try { MC.viewer.removeShape(entry.shape); } catch (err) { /* 忽略 */ }
    });
  }
  MC.bondPickShapes = [];
}
function molRebuildBondPickShapes() {
  molClearBondPickShapes();
  if (!MC.viewer || !MC.viewer.addCylinder) return;
  // 扩胞后原子数成倍增长；拾取圆柱只给原胞（前 baseLen 个原子）建，
  // 否则大超晶胞会额外产生几万个透明圆柱，又变卡。
  const baseLen = MC.sourceFrames && MC.sourceFrames[0] ? MC.sourceFrames[0].length : 0;
  const models = molViewerModels();
  models.forEach(function (m) {
    const modelId = m.getID ? m.getID() : m.id;
    const atoms = m.atoms || [];
    atoms.forEach(function (atom) {
      if (baseLen && atom.index >= baseLen) return;
      (atom.bonds || []).forEach(function (j, pos) {
        if (!Number.isInteger(j) || atom.index >= j) return;
        const other = atoms[j] || molFindAtomByIndex(modelId, j);
        if (!other) return;
        const bond = { model: modelId, a: atom.index, b: j, pos: pos };
        const st = MC.bondStyles[molBondKey(bond)] || {};
        const shape = MC.viewer.addCylinder({
          start: molAtomPos(atom), end: molAtomPos(other),
          radius: Math.max(0.14, (typeof st.radius === "number" ? st.radius : molBondRadius) * 2.2),
          color: "#ffffff", opacity: 0.01, contextMenuEnabled: true,
          clickable: true, callback: molOnBondClick
        });
        if (shape) MC.bondPickShapes.push({ shape: shape, bond: bond });
      });
    });
  });
  if (MC.bondPickShapes.length && MC.viewer.render) MC.viewer.render();
}
function molBondFromPickShape(shape) {
  const list = MC.bondPickShapes || [];
  // 3Dmol 回调首参是 shape 本身（其 clickable 为布尔 true），命中列表里则是
  // {clickable: shape}；两种形式都接受，避免左键点键时取不到 bond。
  const shapes = [shape, shape && shape.clickable && typeof shape.clickable === "object"
    ? shape.clickable : null];
  for (let s = 0; s < shapes.length; s++) {
    if (!shapes[s]) continue;
    for (let i = 0; i < list.length; i++) if (list[i].shape === shapes[s]) return list[i].bond;
  }
  return null;
}
function molIsoFromPickShape(shape) {
  const list = [MC.isoShape, MC.isoNegShape].filter(Boolean);
  const shapes = [shape, shape && shape.clickable && typeof shape.clickable === "object"
    ? shape.clickable : null];
  for (let s = 0; s < shapes.length; s++) {
    if (shapes[s] && list.indexOf(shapes[s]) >= 0) return shapes[s];
  }
  return null;
}
// 键选中：测量模式累加/取消；选中原子模式普通点击单选、Ctrl+点击累加/取消。
function molSelectBond(bond, additive) {
  if (!bond) return false;
  if (!Array.isArray(MC.pickBonds)) MC.pickBonds = [];
  const key = molBondKey(bond);
  const at = MC.pickBonds.findIndex(function (b) { return b && molBondKey(b) === key; });
  if (!additive) {
    MC.pickBonds = [{ model: bond.model, a: bond.a, b: bond.b }];
  } else if (at >= 0) {
    MC.pickBonds.splice(at, 1);
  } else {
    MC.pickBonds.push({ model: bond.model, a: bond.a, b: bond.b });
  }
  MC.pickAtoms = [];
  molDrawMeasure();
  molMarkViewDirty();
  return true;
}
function molSelectBondAt(ev, opts, dryRun) {
  if (!MC.viewer || !(MC.selectMode || MC.measureMode)) return null;
  const hit = molPickDisplayed(ev, ["bond"]);
  if (!hit || hit.kind !== "bond") return null;
  if (dryRun) return { bond: hit.obj, distance: hit.depth };
  const additive = opts && typeof opts.additive === "boolean"
    ? opts.additive : !!(MC.measureMode || (ev && (ev.ctrlKey || ev.metaKey)));
  return molSelectBond(hit.obj, additive);
}
// 左键点在键的透明拾取圆柱上：切换该键键长；可同时选多条键，重复点同一条才取消。
// 与原子测量互斥。3Dmol 调用签名是 (clickable, viewer, event)；右键由 host 的 contextmenu 处理，这里只认左键。
function molOnBondClick(shape, viewer, ev, container, hits) {
  if (MC.longPressHandled) return;
  const button = ev && typeof ev.button === "number" ? ev.button : 0;
  if (button !== 0) return;
  // 选中模式统一由画布 pointerup 的 molPickDisplayed 按显示几何判定，这里避免透明圆柱抢先命中原子。
  if (MC.selectMode) return;
  // 测量模式下点键累加/取消；非测量模式交回画布流程。
  if (!MC.measureMode) { molHidePickPanel(); return; }
  // 3Dmol 把 shape 本体作为第一个参数（shape.clickable 是布尔 true，不是 shape），
  // 不能直接取 shape.clickable；命中的是圆柱时它本身就在 bondPickShapes 里。
  const target = shape;
  const bond = molBondFromPickShape(target);
  if (!bond) return;
  // 键拾取圆柱较粗，可能与原子拾取球重叠；若射线更近命中原子，交回原子点击处理。
  if (viewer && viewer.mouseXY && viewer.targetedObjects && ev) {
    try {
      const xy = viewer.mouseXY(ev.pageX, ev.pageY);
      const atomHits = viewer.targetedObjects(xy.x, xy.y, viewer.clickables || []) || [];
      const atomTarget = molNearestTarget(atomHits, function (h) { return molResolveAtom(h.clickable || h); });
      let bondDist = null;
      (hits || []).some(function (h) {
        if ((h.clickable || h) === target) {
          bondDist = typeof h.distance === "number" && isFinite(h.distance) ? h.distance : 0;
          return true;
        }
        return false;
      });
      if (atomTarget && (bondDist === null || atomTarget.distance < bondDist)) {
        molOnAtomClick(atomTarget.obj, viewer, ev);
        return;
      }
    } catch (err) { /* 比较失败时按键处理 */ }
  }
  molHidePickPanel();
  molSelectBond(bond, !!(MC.measureMode || (ev && (ev.ctrlKey || ev.metaKey))));
}
function molBondDefaults(bond) {
  const st = MC.bondStyles[molBondKey(bond)] || {};
  const low = molFindAtomByIndex(bond.model, bond.a);
  return {
    color: st.color || molBondColor || molDefaultColor(low && low.elem),
    radius: typeof st.radius === "number" ? st.radius : molBondRadius,
    order: molBondOrderSetting(st)
  };
}
// 右键某条已选中的键时，对整个选中键集合批量改属性；未选中的键只作用于自身。
function molBondTargets(bond) {
  const all = Array.isArray(MC.pickBonds) ? MC.pickBonds.filter(Boolean) : [];
  const key = molBondKey(bond);
  if (!all.some(function (b) { return molBondKey(b) === key; })) return [bond];
  return all;
}
function molApplyBondTargets(targets, mutate) {
  if (!targets || !targets.length) return;
  targets.forEach(function (b) { mutate(molBondStyle(b), b); });
  molApplyBondStyles();
}
function molBuildBondPanel(bond) {
  const box = $("molPickStyleBox");
  if (!box) return;
  // 键面板复用同一个容器：改标记，切回空白/原子右键时才能重建“样式设置”。
  box.dataset.mode = "bond";
  box.innerHTML = "";
  const targets = molBondTargets(bond);
  const first = targets[0] || bond;
  const d = molBondDefaults(first);
  const key = molBondKey(first);
  const many = targets.length > 1;
  const group = document.createElement("div");
  group.className = "mol-pick-group";
  // 顺序：键级、键粗、键颜色模式、键颜色（仅“自定义”时显示）。
  group.appendChild(molMakeStyleRow({ id: "molBondPickOrder",
    label: many ? "键级（" + targets.length + " 条键）" : "键级", type: "select",
    options: MOL_BOND_ORDER_OPTIONS,
    get: function () { return d.order === "auto" ? "auto" : String(d.order); },
    set: function (v) {
      molApplyBondTargets(targets, function (st) {
        if (v === "auto") st.order = "auto";
        else {
          const n = molClampBondOrder(v);
          st.order = n === null ? 1 : n;
        }
      });
    } }));
  group.appendChild(molMakeStyleRow({ id: "molBondPickRadius", label: "键粗",
    min: 0.02, max: 0.30, step: 0.01,
    get: function () { return d.radius; },
    set: function (v) { molApplyBondTargets(targets, function (st) { st.radius = v; }); } }));
  group.appendChild(molMakeStyleRow({ id: "molBondPickColorMode", label: "键颜色模式", type: "select",
    options: [{ key: "element", label: "按元素" }, { key: "custom", label: "自定义" }],
    get: function () { return d.color && (MC.bondStyles[key] || {}).color ? "custom" : "element"; },
    set: function (v) {
      molApplyBondTargets(targets, function (st, b) {
        const bk = molBondKey(b);
        if (v === "custom") st.color = d.color;
        else {
          delete st.color;
          if (!Object.keys(st).some(function (k) { return k !== "model" && k !== "a" && k !== "b"; })) {
            delete MC.bondStyles[bk];
          }
        }
      });
      molBuildBondPanel(first);
    } }));
  const colorRow = molMakeStyleRow({ id: "molBondPickColor", label: "键颜色", type: "color",
    get: function () { return d.color; },
    set: function (v) { molApplyBondTargets(targets, function (st) { st.color = v; }); } });
  colorRow.id = "molBondPickColorRow";
  const colorInput = colorRow.querySelector('input[type="color"]');
  const custom = !!(MC.bondStyles[key] || {}).color;
  if (colorInput) colorInput.disabled = !custom;
  colorRow.classList.toggle("hidden", !custom);
  group.appendChild(colorRow);
  box.appendChild(group);
}
function molOpenBondPanel(bond, ev) {
  if (!bond) { molOpenStylePanel(ev); return; }
  const norm = { model: bond.model, a: bond.a, b: bond.b };
  const key = molBondKey(norm);
  const inSelection = (MC.pickBonds || []).some(function (b) { return b && molBondKey(b) === key; });
  if (!inSelection) {
    MC.pickBonds = [norm];
    MC.pickAtoms = [];
    molDrawMeasure();
  }
  MC.styleAtom = null;
  MC.styleBond = norm;
  MC.pickMode = "bond";
  const panel = $("molPickPanel");
  if (!panel) return;
  const title = $("molPickTitle");
  const count = molBondTargets(norm).length;
  if (title) title.textContent = tx("键级") + (count > 1 ? " (" + count + ")" : "");
  panel.setAttribute("aria-label", tx("键级"));
  const colorRow = $("molPickColorRow"), sizeRow = $("molPickSizeRow"), styleBox = $("molPickStyleBox");
  if (colorRow) colorRow.classList.add("hidden");
  if (sizeRow) sizeRow.classList.add("hidden");
  if (styleBox) styleBox.classList.remove("hidden");
  molBuildBondPanel(bond);
  panel.classList.remove("hidden");
  molPositionPickPanel(ev, panel);
  molLayoutColorSwatches();
}

function molResetPickSettings() {
  if (MC.pickMode === "bond") {
    if (MC.styleBond) {
      molBondTargets(MC.styleBond).forEach(molResetBondStyle);
      molBuildBondPanel(MC.styleBond);
    }
    return;
  }
  if (MC.pickMode === "iso") {
    // 等值面设置弹窗的“恢复默认”只重置等值面字段，不影响键、坐标轴等其他外观。
    const iso = MOL_STYLE_GROUPS.find(function (g) { return g.key === "iso"; });
    if (iso) iso.fields.forEach(function (f) { f.set(f.def); });
    molSyncStyleFields();
    return;
  }
  if (MC.pickMode === "axis" || MC.pickMode === "global") {
    // 每个弹窗只重置自己的分组：坐标轴弹窗不动晶格/键；样式弹窗不动坐标轴。
    const keys = MC.pickMode === "axis"
      ? ["axis", "axisColor"] : ["bond", "bonds", "cell", "measure"];
    MOL_STYLE_GROUPS.filter(function (g) { return keys.indexOf(g.key) >= 0; })
      .forEach(function (g) { g.fields.forEach(function (f) { f.set(f.def); }); });
    molSyncStyleFields();
    return;
  }
  molResetAtomStyle();
}

// 取命中列表里最近的一个有效对象及其射线距离。3Dmol 的 targetedObjects 结果按距离升序，
// distance 可直接比较；测试桩若不给 distance 则用数组顺序（下标）作为回退排序依据。
function molNearestTarget(hits, resolve) {
  const list = hits || [];
  for (let i = 0; i < list.length; i++) {
    const obj = resolve(list[i]);
    if (!obj) continue;
    const d = typeof list[i].distance === "number" && isFinite(list[i].distance)
      ? list[i].distance : i;
    return { obj: obj, distance: d };
  }
  return null;
}

// 坐标轴 / 原子 / 键 / 空白处共用的弹窗入口：右键与长按都走这里。
function molOpenContextHere(ev) {
  if (!ev) return;
  if (typeof ev.preventDefault === "function") ev.preventDefault();
  if (ev.target && ev.target.closest && ev.target.closest(".mol-axis-gizmo")) {
    molOpenStylePanel(ev, "axis");
    return;
  }
  molOnContextMenu(ev);
}

function molOnContextMenu(ev) {
  ev.preventDefault();
  if (!MC.viewer) return;
  let atom = null, bond = null, iso = null;
  // 原子/键统一按“显示出来的几何”判定：球半径内才算原子，键宽内才算键。
  const hit = molPickDisplayed(ev);
  if (hit && hit.kind === "atom") atom = hit.obj;
  else if (hit && hit.kind === "bond") bond = hit.obj;
  // 等值面仍用射线拾取（曲面无法用屏幕胶囊近似）。
  if (!atom && !bond) {
    try {
      const xy = MC.viewer.mouseXY(ev.pageX, ev.pageY);
      const menuObjects = MC.viewer.contextMenuEnabledObjects || [];
      const menuHits = menuObjects.length
        ? (MC.viewer.targetedObjects(xy.x, xy.y, menuObjects) || []) : [];
      const isoTarget = molNearestTarget(menuHits.filter(function (h) {
        return !!molIsoFromPickShape(h.clickable);
      }), function (h) { return molIsoFromPickShape(h.clickable); });
      if (isoTarget) iso = isoTarget.obj;
    } catch (err) { /* 拾取失败时按空白处理 */ }
  }
  if (iso) molOpenStylePanel(ev, "iso");
  else if (atom && MC.selectMode) {
    molOpenAtomPanel({ model: atom.model, index: atom.index, elem: atom.elem }, ev);
  }
  else if (atom) molOpenPickPanel(atom, ev);
  else if (bond) molOpenBondPanel(bond, ev);
  else molOpenStylePanel(ev);
}

function molOnAtomClick(atom, viewer, ev) {
  if (MC.selectMode) return;  // 选择模式由画布的 pointer 流程统一处理
  if (MC.longPressHandled) return;
  const button = ev && typeof ev.button === "number" ? ev.button : 1;
  if (button === 2) { molOpenPickPanel(atom, ev); return; }
  if (button !== 0) return;
  if (!MC.measureMode) { molHidePickPanel(); return; }
  molHidePickPanel();
  MC.pickBonds = [];  // 原子测量与键长互斥
  const key = molAtomKey(atom);
  const at = MC.pickAtoms.findIndex(function (a) { return molAtomKey(a) === key; });
  if (at >= 0) MC.pickAtoms.splice(at, 1);
  else MC.pickAtoms.push(atom);
  molDrawMeasure();
  molMarkViewDirty();
}

function getDDValue(menuId) {
  const menu = $(menuId);
  const sel = menu && menu.querySelector('li[aria-selected="true"]');
  return sel ? sel.getAttribute("data-value") : null;
}

function setDDItem(menuId, value) {
  const menu = $(menuId);
  if (!menu) return;
  menu.querySelectorAll("li").forEach(function (li) {
    li.setAttribute("aria-selected", li.getAttribute("data-value") === value ? "true" : "false");
  });
}

function bindDDElements(btn, menu, formatLabel, onChange) {
  if (!btn || !menu) return;
  const wrapper = btn.closest(".mol-dd");
  function listItems() { return Array.prototype.slice.call(menu.querySelectorAll("li")); }
  function clearActive() {
    listItems().forEach(function (li) { li.classList.remove("kb-active"); });
  }
  function choose(li) {
    if (!li) return;
    const btnEl = wrapper && (wrapper.querySelector(".mol-dd-btn") || btn);
    listItems().forEach(function (item) { item.setAttribute("aria-selected", "false"); });
    li.setAttribute("aria-selected", "true");
    // 向下弹出的菜单用 ▼，其余沿用 ▲；图标型按钮只更新内部标签，不覆盖 SVG。
    const caret = wrapper && wrapper.getAttribute("data-direction") === "down" ? "▼" : "▲";
    if (btnEl && btnEl.getAttribute("data-keep-content") === "1") {
      // 图标型按钮保持原样（SVG + 箭头），不写任何文字标签。
    } else if (formatLabel) btnEl.textContent = formatLabel(li);
    else btnEl.textContent = tx(li.textContent) + "\u00a0" + caret;
    wrapper.classList.remove("open");
    clearActive();
    if (onChange) onChange(li.getAttribute("data-value"));
  }
  function openMenu() {
    document.querySelectorAll(".mol-dd.open").forEach(function (d) { d.classList.remove("open"); });
    if (wrapper) wrapper.classList.add("open");
  }
  btn.onclick = function (ev) {
    ev.stopPropagation();
    const wasOpen = wrapper.classList.contains("open");
    if (wasOpen) { wrapper.classList.remove("open"); clearActive(); }
    else { openMenu(); clearActive(); }
  };
  menu.addEventListener("click", function (ev) {
    const li = ev.target.closest("li");
    if (!li) return;
    ev.stopPropagation();
    choose(li);
  });
  // 方向键控制：↑/↓ 打开并移动高亮，Enter/空格选中，Esc 关闭。
  // 阻止冒泡，避免方向键落到全局视图旋转/原子移动快捷键。
  btn.addEventListener("keydown", function (ev) {
    const items = listItems();
    if (!items.length) return;
    if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
      ev.preventDefault();
      ev.stopPropagation();
      if (!wrapper.classList.contains("open")) { openMenu(); clearActive(); }
      let idx = items.findIndex(function (li) { return li.classList.contains("kb-active"); });
      if (idx < 0) idx = items.findIndex(function (li) { return li.getAttribute("aria-selected") === "true"; });
      const dir = ev.key === "ArrowDown" ? 1 : -1;
      idx = idx < 0 ? (dir > 0 ? 0 : items.length - 1) : (idx + dir + items.length) % items.length;
      clearActive();
      items[idx].classList.add("kb-active");
      if (items[idx].scrollIntoView) items[idx].scrollIntoView({ block: "nearest" });
    } else if (ev.key === "Enter" || ev.key === " ") {
      if (!wrapper.classList.contains("open")) return;
      ev.preventDefault();
      ev.stopPropagation();
      const active = menu.querySelector("li.kb-active");
      if (active) choose(active);
    } else if (ev.key === "Escape") {
      if (!wrapper.classList.contains("open")) return;
      ev.preventDefault();
      ev.stopPropagation();
      wrapper.classList.remove("open");
      clearActive();
    }
  });
}
function bindDD(btnId, menuId, formatLabel, onChange) {
  bindDDElements($(btnId), $(menuId), formatLabel, onChange);
}

// 旋转下拉：X/Y/Z 轴、角度
function getMolAxis() { return getDDValue("molAxisMenu") || "z"; }
let molCustomAngle = 30;
function getMolAngle() {
  const v = getDDValue("molAngleMenu");
  if (v === "custom") return Number(molCustomAngle) || 30;
  return Number(v) || 30;
}
function getMolZoomStep() { return Number(getDDValue("molZoomStepMenu")) || 1.25; }
function getMolSpeed() { return Number(getDDValue("molSpeedMenu")) || 1; }
function setMolDensityKindItems(items, currentIndex) {
  const menu = document.getElementById("molDensityKindMenu");
  const btn = document.getElementById("molDensityKindBtn");
  if (!menu || !btn) return;
  menu.innerHTML = "";
  btn.classList.toggle("hidden", items.length <= 1);
  items.forEach(function (g, i) {
    const li = document.createElement("li");
    li.setAttribute("role", "option");
    li.setAttribute("data-value", String(i));
    li.textContent = tx(g.label);
    if (i === currentIndex) li.setAttribute("aria-selected", "true");
    menu.appendChild(li);
  });
  const cur = menu.querySelector('li[aria-selected="true"]');
  const wrap = btn.closest(".mol-dd");
  const caret = wrap && wrap.getAttribute("data-direction") === "down" ? "▼" : "▲";
  btn.textContent = cur ? cur.textContent + " " + caret : "";
}
function getMolDensityKind() {
  return Number(getDDValue("molDensityKindMenu")) || 0;
}

// 正对 X/Y/Z 已合并为一个图标下拉（上拉弹框），保留原 molFaceAxis 行为。
(function () {
  const btn = $("molFaceBtn"), menu = $("molFaceMenu");
  if (!btn || !menu) return;
  bindDDElements(btn, menu, null, function (val) {
    molFaceAxis(String(val || "").toLowerCase());
  });
})();
bindDD("molZoomStepBtn", "molZoomStepMenu", function (li) { return li.textContent + " ▲"; });
bindDD("molAxisBtn", "molAxisMenu", function (li) {
  if (IS_EN) return li.textContent.replace(" axis", "") + " axis ▲";
  return li.textContent.replace(" 轴", "") + "轴 ▲";
});
// 展开“自定义旋转角度”输入框：鼠标点击条目与键盘选中共用同一入口。
function molOpenAngleCustomEdit() {
  const menu = $("molAngleMenu");
  const li = menu && menu.querySelector('li[data-value="custom"]');
  const edit = li && li.querySelector(".mol-angle-custom-edit");
  const input = $("molAngleCustomInput");
  if (!edit || !input) return;
  if (edit.classList.contains("hidden")) {
    input.value = String(molCustomAngle);
    edit.classList.remove("hidden");
  }
  try { input.focus(); input.select(); } catch (e) {}
}
bindDD("molAngleBtn", "molAngleMenu", function (li) {
  if (li.getAttribute("data-value") === "custom") {
    return String(molCustomAngle) + "° ▲";
  }
  return li.textContent + " ▲";
}, function (value) {
  // 方向键选中“自定义”时与鼠标点击一致：展开输入框并聚焦。
  if (value !== "custom") return;
  const btn = $("molAngleBtn");
  const wrapper = btn && btn.closest(".mol-dd");
  if (wrapper) wrapper.classList.add("open");
  molOpenAngleCustomEdit();
});
(function bindMolAngleCustomInput() {
  const menu = $("molAngleMenu");
  const li = menu && menu.querySelector('li[data-value="custom"]');
  const text = li && li.querySelector(".mol-angle-custom-text");
  const edit = li && li.querySelector(".mol-angle-custom-edit");
  const input = $("molAngleCustomInput");
  const ok = $("molAngleCustomOk");
  if (!li || !text || !edit || !input || !ok) return;
  function closeEdit() { edit.classList.add("hidden"); }
  function apply() {
    const raw = String(input.value || "").trim();
    const n = Number(raw);
    if (!raw || !isFinite(n) || n < 1 || n > 360) {
      toast(tx("旋转角度须为 1-360 度"), true);
      try { input.focus(); } catch (e) {}
      return;
    }
    molCustomAngle = n;
    const label = tx("自定义") + "(" + n + "°)";
    text.textContent = label;
    const btn = $("molAngleBtn");
    if (btn) btn.textContent = n + "° ▲";
    setDDItem("molAngleMenu", "custom");
    closeEdit();
    const wrapper = li.closest(".mol-dd");
    if (wrapper) wrapper.classList.remove("open");
  }
  // 整行都可展开输入框；编辑框内部有自己的处理器，不会被这里重复触发。
  li.addEventListener("click", function (ev) {
    if (ev.target.closest && ev.target.closest(".mol-angle-custom-edit")) return;
    ev.preventDefault(); ev.stopPropagation();
    molOpenAngleCustomEdit();
  });
  ok.addEventListener("click", function (ev) { ev.preventDefault(); ev.stopPropagation(); apply(); });
  input.addEventListener("keydown", function (ev) {
    ev.stopPropagation();
    if (ev.key === "Enter") { ev.preventDefault(); apply(); }
    else if (ev.key === "Escape") {
      ev.preventDefault(); closeEdit();
      const wrapper = li.closest(".mol-dd");
      if (wrapper) wrapper.classList.remove("open");
    }
  });
  edit.addEventListener("click", function (ev) { ev.stopPropagation(); });
  menu.addEventListener("click", function (ev) {
    if (!ev.target.closest('li[data-value="custom"]')) closeEdit();
  });
  document.addEventListener("click", function (ev) {
    if (!ev.target.closest(".mol-dd")) closeEdit();
  });
})();
bindDD("molSpeedBtn", "molSpeedMenu", function (li) { return li.textContent + "\u00a0▼"; }, function () {
  if (MC.timer) startMolPlay(MC.playDir || 1);
});
bindDD("molDensityKindBtn", "molDensityKindMenu", null, function (val) {
  switchMolDensityGroup(Number(val) || 0);
});
bindDD("mediaSpeedBtn", "mediaSpeedMenu", function (li) { return li.textContent + " ▲"; }, function (val) {
  if (quickMedia) quickMedia.playbackRate = Number(val) || 1;
});
$("mediaPlay").onclick = function () {
  if (!quickMedia) return;
  if (quickMedia.paused) {
    const p = quickMedia.play();
    if (p && p.catch) p.catch(function () {});
  } else quickMedia.pause();
};
$("mediaRange").oninput = function () {
  if (!quickMedia) return;
  const d = isFinite(quickMedia.duration) ? quickMedia.duration : 0;
  quickMedia.currentTime = Math.max(0, Math.min(d, Number(this.value) || 0));
};
$("mediaMute").onclick = function () {
  if (!quickMedia) return;
  quickMedia.muted = !quickMedia.muted;
  setMediaMuteIcon(quickMedia.muted);
};

// 左下角控件闲置淡出：与图片查看器一致，任何交互都重新显示，2.6s 后淡出。
let molZoomIdleTimer = null;
let molViewPointerHeld = false;
const MOL_ZOOM_IDLE_MS = 2600;
function molRevealZoomCtl() {
  const host = $("molCanvas");
  const ctls = host ? Array.prototype.slice.call(
    host.querySelectorAll(".zoom-ctl, .mol-topbar > .mol-density-group, .mol-topbar > .mol-player")) : [];
  if (!ctls.length) return;
  ctls.forEach(function (ctl) { ctl.classList.remove("idle"); });
  clearTimeout(molZoomIdleTimer);
  // 拖动旋转/平移期间保持显示，松开鼠标后才开始计时淡出。
  if (molViewPointerHeld) return;
  molZoomIdleTimer = setTimeout(function () {
    ctls.forEach(function (ctl) { ctl.classList.add("idle"); });
  }, MOL_ZOOM_IDLE_MS);
}
// 密度类型与帧播放按各自数据显隐；二者都出现时触发浮层显示（等值面/透明度在设置弹窗中）。
function molSyncExtraCtl() {
  const density = $("molDensityGroup"), player = $("molPlayer");
  const visible = !!(density && !density.classList.contains("hidden")) ||
                  !!(player && !player.classList.contains("hidden"));
  if (visible) molRevealZoomCtl();
}
function molBeginViewInteraction() {
  molViewPointerHeld = true;
  molRevealZoomCtl();
}
function molEndViewInteraction() {
  molViewPointerHeld = false;
  molRevealZoomCtl();
  // 拖拽/旋转结束立即把视角写入 JSON，不必等合并窗口或点“存档”。
  molAutoSaveArchive(true);
}

function molZoom(inward) {
  if (!MC.viewer) return;
  const step = Number(getMolZoomStep()) || 1.25;
  MC.viewer.zoom(inward ? step : 1 / step, 0);
  MC.viewer.render();
  molSyncZoomCtl();
  molRevealZoomCtl();
  molMarkViewDirty();
}

// 3D 结构窗左下角控件：缩放滑杆 + 重置/视角/正对按钮。
// 滑杆值表示相对打开结构时初始视图的缩放倍数（0.2–8×）。
function molZoomFactor() {
  const v = MC.viewer;
  if (!v || !MC.home || !Array.isArray(MC.home.view) || typeof v.getView !== "function") return 1;
  const camZ = Number(v.CAMERA_Z) || 20;
  const homeD = camZ - MC.home.view[3];
  const curD = camZ - v.getView()[3];
  if (!(homeD > 0) || !(curD > 0)) return 1;
  return Math.min(8, Math.max(0.2, homeD / curD));
}
function molSyncZoomCtl() {
  const slider = $("molZoomRange");
  if (slider) slider.value = String(molZoomFactor());
}
function molSetZoomFactor(factor) {
  const v = MC.viewer;
  if (!v || !MC.home || !Array.isArray(MC.home.view) || typeof v.getView !== "function") return;
  const next = Math.min(8, Math.max(0.2, Number(factor) || 1));
  const camZ = Number(v.CAMERA_Z) || 20;
  const homeD = camZ - MC.home.view[3];
  let z = camZ - homeD / next;
  if (typeof v.adjustZoomToLimits === "function") z = v.adjustZoomToLimits(z);
  const view = v.getView().slice();
  view[3] = z;
  v.setView(view);
  v.render();
  molDrawAxisGizmo();
  molSyncZoomCtl();
  molRevealZoomCtl();
  molMarkViewDirty();
}
// 清空 3D 画布时保留浮层控件：视角/正对按钮、密度类型与帧播放控件
// 都是从工具栏移动进来的，若随 innerHTML 一起清除，后续无法重建。
// 右上角 .mol-topbar 同样必须保留：molDensityGroup/molPlayer 已移入其中，
// 删掉顶栏会让它们脱离文档，导致打开结构时 $(id) 返回 null。
function molClearMolCanvas(host) {
  if (!host) return;
  Array.prototype.slice.call(host.children).forEach(function (child) {
    if (!child.classList ||
        (!child.classList.contains("zoom-ctl") &&
         !child.classList.contains("mol-topbar"))) host.removeChild(child);
  });
}
function molEnsureZoomCtl() {
  const host = $("molCanvas");
  if (!host || $("molZoomRange")) return;
  const ctl = document.createElement("div");
  ctl.className = "zoom-ctl mol-zoom-ctl";
  ctl.setAttribute("role", "group");
  ctl.setAttribute("aria-label", tx("结构缩放"));

  // 重置按钮与视角正交/透视、正对 X/Y/Z 按钮从工具栏源码容器移入左下角，
  // 位于缩放滑杆右侧；重置排在视角按钮左边，原按钮的事件绑定保持不变。
  const view = document.createElement("div");
  view.className = "mol-view-group";
  view.setAttribute("role", "group");
  // 视角按钮在前、重置在其右；正对 X/Y/Z 合并为图标下拉，连同旋转控件插到视角按钮左边。
  // 注意此时 view 尚未挂入文档，不能用 getElementById 再取其中的按钮。
  let firstViewBtn = null;
  ["molProj", "molReset"].forEach(function (id) {
    const btn = document.getElementById(id);
    if (btn) {
      view.appendChild(btn);
      if (!firstViewBtn) firstViewBtn = btn;
    }
  });
  ["molFaceBtn", "molAxisBtn", "molAngleBtn", "molRotL", "molRotR"].forEach(function (id) {
    const el = document.getElementById(id);
    if (!el || !firstViewBtn) return;
    const item = el.closest(".mol-dd") || el;
    if (item.querySelector(".mol-dd-menu")) item.classList.add("mol-dd-left");
    view.insertBefore(item, firstViewBtn);
  });

  const slider = document.createElement("input");
  slider.type = "range";
  slider.id = "molZoomRange";
  slider.min = "0.2";
  slider.max = "8";
  slider.step = "0.05";
  slider.value = "1";
  slider.title = tx("结构缩放");
  slider.setAttribute("aria-label", slider.title);
  // 缩放比例/放大/缩小排在缩放滑杆左边，旋转与视角按钮在其右侧，打成一个整体。
  const zoomRow = document.createElement("div");
  zoomRow.className = "mol-zoom-row";
  zoomRow.appendChild(slider);
  zoomRow.appendChild(view);
  ["molZoomStepBtn", "molZoomIn", "molZoomOut"].forEach(function (id) {
    const el = document.getElementById(id);
    if (!el) return;
    const item = el.closest(".mol-dd") || el;
    if (item.querySelector(".mol-dd-menu")) item.classList.add("mol-dd-left");
    zoomRow.insertBefore(item, slider);
  });
  ctl.appendChild(zoomRow);
  host.appendChild(ctl);

  // 密度类型切换与帧播放工具栏放到浮窗右上角（独立于左下角缩放控件）。
  let topbar = host.querySelector(".mol-topbar");
  if (!topbar) {
    topbar = document.createElement("div");
    topbar.className = "mol-topbar";
    host.appendChild(topbar);
  }
  ["molDensityGroup", "molPlayer"].forEach(function (id) {
    const el = document.getElementById(id);
    if (el) topbar.appendChild(el);
  });
  molSyncExtraCtl();
  slider.addEventListener("input", function () { molSetZoomFactor(Number(this.value) || 1); });
  if (!host._mctaZoomRevealBound) {
    host._mctaZoomRevealBound = true;
    host.addEventListener("pointerdown", molBeginViewInteraction, true);
    host.addEventListener("click", molRevealZoomCtl, true);
    host.addEventListener("wheel", molRevealZoomCtl, { passive: true, capture: true });
    if (!window._mctaZoomPointerRelease) {
      window._mctaZoomPointerRelease = true;
      ["pointerup", "pointercancel"].forEach(function (name) {
        document.addEventListener(name, function () {
          if (molViewPointerHeld) molEndViewInteraction();
        }, true);
      });
    }
  }
  ctl.addEventListener("pointerenter", molRevealZoomCtl);
  ctl.addEventListener("pointermove", molRevealZoomCtl);
  molRevealZoomCtl();
}
function molResetHomeView() {
  const v = MC.viewer;
  if (!v || !MC.home || !Array.isArray(MC.home.view)) return;
  v.setView(MC.home.view);
  if (MC.home.look && v.lookingAt) {
    if (typeof v.lookingAt.copy === "function") v.lookingAt.copy(MC.home.look);
    else { v.lookingAt.x = MC.home.look.x; v.lookingAt.y = MC.home.look.y; v.lookingAt.z = MC.home.look.z; }
    if (v.camera && typeof v.camera.lookAt === "function") v.camera.lookAt(v.lookingAt);
  }
  v.render();
  molDrawAxisGizmo();
  molSyncZoomCtl();
  molRevealZoomCtl();
  molMarkViewDirty();
}

// 原子取景点：圆心 + 半径在三个轴向的端点。只按圆心取景时，大半径原子（尤其是
// 晶格隐藏、只剩原子的情况）会把球面留在窗口外。
function molPushAtomFitPoints(atom, pts) {
  const sphere = atom.style && atom.style.sphere;
  if (sphere && sphere.hidden) return;
  const p = molAtomPos(atom);
  pts.push(p);
  const r = Math.abs(Number(sphere && sphere.radius) || 0);
  if (r > 0) {
    pts.push({ x: p.x + r, y: p.y, z: p.z });
    pts.push({ x: p.x - r, y: p.y, z: p.z });
    pts.push({ x: p.x, y: p.y + r, z: p.z });
    pts.push({ x: p.x, y: p.y - r, z: p.z });
    pts.push({ x: p.x, y: p.y, z: p.z + r });
    pts.push({ x: p.x, y: p.y, z: p.z - r });
  }
}

// 当前显示内容的模型坐标点：可见原子（含半径） + 晶格外框 8 个角点（超晶胞外边界）。
function molFitPoints() {
  const pts = [];
  if (molAtomsVisible !== false && MC.viewer) {
    let atoms = [];
    // selectedAtoms 直接给出当前帧真正显示的原子，避免旧模型或额外模型混进取景范围。
    if (typeof MC.viewer.selectedAtoms === "function") {
      try { atoms = MC.viewer.selectedAtoms({}) || []; } catch (err) { atoms = []; }
    }
    if (atoms.length) atoms.forEach(function (atom) { molPushAtomFitPoints(atom, pts); });
    else molViewerModels().forEach(function (m) {
      (m.atoms || []).forEach(function (atom) { molPushAtomFitPoints(atom, pts); });
    });
  }
  if (MC.cell && MC.cell.length >= 3 && molCellStyle.visible !== false) {
    const n = molCellRepeat();
    for (let a = 0; a <= 1; a++) for (let b = 0; b <= 1; b++) for (let c = 0; c <= 1; c++) {
      pts.push(molCellCorner(MC.cell, a * n[0], b * n[1], c * n[2]));
    }
  }
  return pts;
}

// modelToScreen 返回的是文档坐标，取景时要先把画布页内偏移换算回来。
function molFitCanvasOffset(v, host) {
  if (v && typeof v.canvasOffset === "function") {
    try {
      const off = v.canvasOffset() || {};
      if (isFinite(off.left) && isFinite(off.top)) return { x: off.left, y: off.top };
    } catch (err) { /* 退回画布位置计算 */ }
  }
  if (host && typeof host.getBoundingClientRect === "function") {
    try {
      const r = host.getBoundingClientRect();
      return { x: r.left + (window.pageXOffset || 0), y: r.top + (window.pageYOffset || 0) };
    } catch (err) { /* 使用原点 */ }
  }
  return { x: 0, y: 0 };
}

// 相机 lookAt 在场景坐标，modelToScreen 会额外套一层 modelGroup 变换；
// 这里直接投影 lookAt 得到屏幕中心，兼容存档恢复后的非零平移。
function molFitScreenCenter(v, host, off) {
  const W = host && host.clientWidth, H = host && host.clientHeight;
  try {
    if (v && v.projector && v.camera && v.lookingAt && typeof v.projector.projectVector === "function") {
      const look = v.lookingAt;
      const p = typeof look.clone === "function" ? look.clone() : { x: look.x, y: look.y, z: look.z };
      v.projector.projectVector(p, v.camera);
      if (isFinite(p.x) && isFinite(p.y)) {
        const xr = v.renderer && typeof v.renderer.getXRatio === "function" ? v.renderer.getXRatio() : 1;
        const yr = v.renderer && typeof v.renderer.getYRatio === "function" ? v.renderer.getYRatio() : 1;
        const col = v.col || 0, row = v.row || 0;
        const vw = v.WIDTH || W, vh = v.HEIGHT || H;
        return {
          x: off.x + col * vw / xr + vw / xr * (p.x + 1) / 2,
          y: off.y + (yr - row - 1) * vh / yr - vh / yr * (p.y - 1) / 2
        };
      }
    }
  } catch (err) { /* 不能投影时按画布正中处理 */ }
  return { x: off.x + W / 2, y: off.y + H / 2 };
}

// 当前可见内容在屏幕上的包围盒，以及镜头中心在屏幕上的位置。
function molFitScreenBounds(v, host, pts) {
  if (!v || typeof v.modelToScreen !== "function" || !pts || !pts.length) return null;
  const scr = v.modelToScreen(pts) || [];
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
  scr.forEach(function (p) {
    if (!p || !isFinite(p.x) || !isFinite(p.y)) return;
    minX = Math.min(minX, p.x); maxX = Math.max(maxX, p.x);
    minY = Math.min(minY, p.y); maxY = Math.max(maxY, p.y);
  });
  if (!isFinite(minX) || !isFinite(minY)) return null;
  const off = molFitCanvasOffset(v, host);
  const center = molFitScreenCenter(v, host, off);
  return {
    w: maxX - minX, h: maxY - minY,
    midX: (minX + maxX) / 2, midY: (minY + maxY) / 2,
    centerX: center.x, centerY: center.y
  };
}

// 把当前显示内容完整放进窗口。范围由 molFitPoints 决定：晶胞可见时包含晶胞/超晶胞
// 外框，晶胞隐藏时只包含可见原子。zoomTo 只按包围球定镜头，对不对称晶胞或已平移过的
// 视图仍可能把角点留在窗口外；因此按最终屏幕包围盒迭代校正平移与缩放。
function molFitToView() {
  if (!MC.viewer) return;
  try { MC.viewer.zoomTo(); } catch (err) { /* 视图不支持时保持原样 */ }
  try {
    const v = MC.viewer, host = $("molCanvas");
    const W = host && host.clientWidth, H = host && host.clientHeight;
    const pts = molFitPoints();
    if (W && H && pts.length && typeof v.zoom === "function") {
      const fill = 0.84;
      for (let i = 0; i < 3; i++) {
        const b = molFitScreenBounds(v, host, pts);
        if (!b) break;
        let moved = false;
        const dx = b.centerX - b.midX, dy = b.centerY - b.midY;
        if ((Math.abs(dx) > 0.5 || Math.abs(dy) > 0.5) && typeof v.translateScene === "function") {
          v.translateScene(dx, dy);
          moved = true;
        }
        const b2 = molFitScreenBounds(v, host, pts);
        if (!b2 || !(b2.w > 0 && b2.h > 0)) break;
        const factor = Math.min(W * fill / b2.w, H * fill / b2.h);
        let scaled = false;
        // 允许缩小：晶胞可见但超出原子范围时必须退远，才能把晶胞完整放进来。
        if (isFinite(factor) && factor > 0.001 && factor < 20 && Math.abs(factor - 1) > 0.01) {
          v.zoom(factor, 0);
          scaled = true;
        }
        if (!moved && !scaled) break;
      }
    }
  } catch (err) { /* 投影不可用时保留 zoomTo 的结果 */ }
  MC.viewer.render();
  molDrawAxisGizmo();
  molSyncZoomCtl();
  molRevealZoomCtl();
  molMarkViewDirty();
}

// 四元数乘法（[x,y,z,w]），与 3Dmol 的 quaternion.multiply 顺序一致：a * b 表示在 a 之后再施加 b 的本地旋转。
function molQuatMul(a, b) {
  return [
    a[3] * b[0] + a[0] * b[3] + a[1] * b[2] - a[2] * b[1],
    a[3] * b[1] - a[0] * b[2] + a[1] * b[3] + a[2] * b[0],
    a[3] * b[2] + a[0] * b[1] - a[1] * b[0] + a[2] * b[3],
    a[3] * b[3] - a[0] * b[0] - a[1] * b[1] - a[2] * b[2]
  ];
}
function molQuatAxisAngle(axis, deg) {
  const half = deg * Math.PI / 360;
  const s = Math.sin(half);
  return [axis[0] * s, axis[1] * s, axis[2] * s, Math.cos(half)];
}

// 视角正对某个坐标轴：3Dmol 默认从 +z 看向原点（旋转四元数为单位元），
// 正对 x/y 只需把模型转到对应轴朝向屏幕；保留平移与缩放，随后重新自适应。
function molFaceAxis(axis) {
  if (!MC.viewer || typeof MC.viewer.setView !== "function") return;
  const view = typeof MC.viewer.getView === "function" ? MC.viewer.getView() : null;
  if (!view || view.length < 8) return;
  const s = Math.SQRT1_2;
  let q = axis === "x" ? [0, -s, 0, s] : axis === "y" ? [s, 0, 0, s] : [0, 0, 0, 1];
  // 右手法则：拇指指向观察者时正角为逆时针。正对 X 还要再顺时针 90°（-90°），
  // 正对 Y 还要再逆时针 90°（+90°）；两者都绕各自正对的轴（屏幕法线）追加本地旋转。
  if (axis === "x") q = molQuatMul(q, molQuatAxisAngle([1, 0, 0], -90));
  else if (axis === "y") q = molQuatMul(q, molQuatAxisAngle([0, 1, 0], 90));
  MC.viewer.setView([view[0], view[1], view[2], view[3], q[0], q[1], q[2], q[3]]);
  molFitToView();
}

// 把“显示配置”恢复到页面初始值：全局样式（外观/键/晶格/坐标轴/轴颜色/测量/等值面）、
// 逐原子与逐键样式、选中与测量标注、坐标轴指示器位置。不含相机/帧/投影/home。
// 打开新结构时先调用本函数，保证不沿用上一个结构留下的显示设置；
// 若存在 _mcta.json 存档，再由 molApplyArchive 在其上逐字段覆盖。
function molResetDisplayDefaults() {
  if (!MC.viewer) return;
  // 1) 全局样式字段恢复到页面初始值（MOL_STYLE_FIELDS 加载时已把 def 记为初始值；
  //    等值面的 def 在 configureMolDensity 中按当前密度数据更新）。
  MOL_STYLE_FIELDS.forEach(function (f) { f.set(f.def); });
  molSyncStyleFields();

  // 2) 逐原子颜色/大小恢复默认
  MC.atomStyles = {};
  molApplyDefaultAtomStyle();
  // 2b) 逐键样式恢复默认（同时清掉被虚线改写的键级基准）
  MC.bondStyles = {};
  MC.bondBaseOrders = {};
  molApplyBondStyles();
  molApplyVisibility();
  molRebuildBondPickShapes();

  // 3) 清除选中与测量标注，并关闭测量模式
  MC.measureMode = false;
  molSyncMeasureButton();
  molClearMeasure(true);
  molHidePickPanel();

  // 4) 坐标轴指示器回到默认左上角贴边
  molGizmoPos = null;
  const host = $("molCanvas");
  if (host) {
    host._gizmoPos = null;
    const cv = host.querySelector(".mol-axis-gizmo");
    if (cv) {
      cv.style.left = "0px";
      cv.style.top = "0px";
      cv.style.bottom = "auto";
    }
  }
}

// “重置”回到未打开任何 _mcta.json 存档时的初始状态：
// 视图/相机、投影、帧，以及显示配置（全局样式、逐原子样式、选中与测量、坐标轴指示器位置）全部复位。
function resetMolView() {
  if (!MC.viewer) return;
  stopMolPlay();

  // 1) 显示配置恢复默认
  molResetDisplayDefaults();

  // 2) 投影 / 帧 / 相机视图复位到无存档时的 home
  molSetProjection(true);
  if (MC.frames > 1) {
    MC.index = 0;
    MC.viewer.setFrame(0);
    $("molRange").value = "0";
  }
  if (MC.home) {
    MC.viewer.setView(MC.home.view);
    if (MC.home.look && MC.viewer.lookingAt) {
      MC.viewer.lookingAt.copy(MC.home.look);
      MC.viewer.camera.lookAt(MC.viewer.lookingAt);
    }
  }

  MC.archive = null;
  MC.viewer.render();
  molLabel();
  molDrawAxisGizmo();
  molSyncZoomCtl();
}

// 把当前画面导出为图片：PNG 保留透明背景，JPEG/WebP 先垫白底。
// factor > 1 时先把渲染尺寸放大再取图，得到更高分辨率的图。
function saveMolImage(factor, format, filename) {
  if (!MC.viewer) return;
  const ext = format === "jpg" ? "jpg" : format;
  const mime = format === "jpg" ? "image/jpeg" : format === "webp" ? "image/webp" : "image/png";
  const finish = function (uri) {
    const img = new Image();
    img.onload = function () {
      const canvas = document.createElement("canvas");
      canvas.width = img.width;
      canvas.height = img.height;
      const ctx = canvas.getContext("2d");
      if (mime !== "image/png") {
        ctx.fillStyle = "#ffffff";
        ctx.fillRect(0, 0, canvas.width, canvas.height);
      }
      ctx.drawImage(img, 0, 0);
      // 坐标轴指示器是覆盖在画布上的独立 2D canvas，不属于 3Dmol 渲染结果；
      // 3D 标签现在也是 DOM 覆盖层。两者都需按画布位置与导出比例尺叠加进去。
      const host = $("molCanvas");
      const sx = host && host.clientWidth ? canvas.width / host.clientWidth : 1;
      const sy = host && host.clientHeight ? canvas.height / host.clientHeight : 1;
      const gizmo = host && host.querySelector(".mol-axis-gizmo");
      if (gizmo && gizmo.style.display !== "none" && gizmo.width && gizmo.height) {
        const cssSize = MOL_GIZMO_SIZE || parseFloat(gizmo.style.width) || gizmo.width;
        const left = parseFloat(gizmo.style.left) || 0;
        const top = parseFloat(gizmo.style.top) || 0;
        ctx.drawImage(gizmo, left * sx, top * sy, cssSize * sx, cssSize * sy);
      }
      const lineCanvas = host && host.querySelector(".mol-line-overlay");
      if (lineCanvas && lineCanvas.width && lineCanvas.height) {
        ctx.drawImage(lineCanvas, 0, 0, lineCanvas.width, lineCanvas.height, 0, 0, canvas.width, canvas.height);
      }
      const overlay = host && host.querySelector(".mol-label-overlay");
      if (overlay) {
        ctx.save();
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        Array.prototype.forEach.call(overlay.children, function (el) {
          if (el.style.display === "none") return;
          const cs = window.getComputedStyle ? getComputedStyle(el) : null;
          // 用拆分后的属性构造，避免 computed font 里带 line-height 影响 canvas 解析。
          ctx.font = cs
            ? [cs.fontStyle, cs.fontWeight, cs.fontSize, cs.fontFamily].filter(Boolean).join(" ")
            : el.style.font;
          ctx.fillStyle = (cs && cs.color) || el.style.color || "#000000";
          ctx.fillText(el.textContent,
            (parseFloat(el.style.left) || 0) * sx, (parseFloat(el.style.top) || 0) * sy);
        });
        ctx.restore();
      }
      const done = function (blob) {
        if (!blob || blob.type !== mime) {
          toast(tx("当前浏览器不支持导出 ") + ext.toUpperCase() + tx("，请改用 PNG"), true);
          return;
        }
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = filename;
        document.body.appendChild(link);
        link.click();
        link.remove();
        setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
        toast("已导出 " + filename);
      };
      if (canvas.toBlob) canvas.toBlob(done, mime, 0.95);
      else done(null);
    };
    img.onerror = function () { toast("导出图片失败", true); };
    img.src = uri;
  };
  MC.viewer.render();
  if (factor <= 1) {
    finish(MC.viewer.pngURI());
    return;
  }
  // 临时放大渲染尺寸取图，再恢复原尺寸；上限 4096 像素，避免超出显卡视口限制
  const width = MC.viewer.WIDTH;
  const height = MC.viewer.HEIGHT;
  const ratio = width > 0 ? (MC.viewer.getCanvas().width / width) || 1 : 1;
  const cap = 4096;
  const mul = Math.max(1, Math.min(factor, cap / (width * ratio), cap / (height * ratio)));
  MC.viewer.setWidth(Math.round(width * mul));
  MC.viewer.setHeight(Math.round(height * mul));
  MC.viewer.render();
  const uri = MC.viewer.pngURI();
  MC.viewer.setWidth(width);
  MC.viewer.setHeight(height);
  MC.viewer.resize();
  MC.viewer.render();
  finish(uri);
}

// 保存前在弹窗中选择格式、分辨率倍数并确认文件名

function molSaveOptions() {
  const format = $("molFormat").value;
  const ext = format === "jpg" ? "jpg" : format;
  const factor = Math.max(1, Number($("molScale").value) || 1);
  const base = (MC.baseName || "structure").replace(/\.[^.]+$/, "");
  const suffix = (MC.frames > 1 ? "-" + (MC.index + 1) : "") + "-" + factor + "x";
  return { factor: factor, format: format, ext: ext, filename: base + suffix + "." + ext };
}

function syncMolSaveName() {
  if (!MC.saveJob) return;
  MC.saveJob = molSaveOptions();
  $("molSaveName").value = MC.saveJob.filename;
}

function openMolSave() {
  if (!MC.viewer) return;
  MC.saveJob = molSaveOptions();
  $("molSaveName").value = MC.saveJob.filename;
  $("molSaveBox").classList.remove("hidden");
  $("molSaveName").focus();
  $("molSaveName").select();
}

function closeMolSave() {
  $("molSaveBox").classList.add("hidden");
  MC.saveJob = null;
  if (molSaveResolve) {
    const done = molSaveResolve;
    molSaveResolve = null;
    done(false);
  }
}

function confirmMolSave() {
  if (!MC.saveJob) { closeMolSave(); return; }
  const job = molSaveOptions();
  const typed = $("molSaveName").value.trim();
  const name = /\.[^.\/]+$/.test(typed) ? typed : (typed || "structure") + "." + job.ext;
  $("molSaveBox").classList.add("hidden");
  MC.saveJob = null;
  if (molSaveResolve) {
    const done = molSaveResolve;
    molSaveResolve = null;
    done(true);
  }
  saveMolImage(job.factor, job.format, name);
}

// ---- 3D 视图存档：旋转/平移/缩放、投影、帧、样式与原子标注 ----
// 存档文件名 = 完整结构文件名（保留扩展名）+ "_mcta.json"，与结构同目录；
// 例如 structure.cif -> structure.cif_mcta.json，避免不同扩展名的同名结构混淆。
function molArchivePath(structPath) {
  const cleaned = String(structPath || "").replace(/\\/g, "/");
  const slash = cleaned.lastIndexOf("/");
  const dir = slash >= 0 ? cleaned.slice(0, slash + 1) : "";
  const name = slash >= 0 ? cleaned.slice(slash + 1) : cleaned;
  return dir + name + "_mcta.json";
}

// 从当前 viewer 采集视图状态。getView() 为 [平移x,y,z, 缩放z, 四元数x,y,z,w]。
function molCaptureArchive() {
  const viewer = MC.viewer;
  if (!viewer) return null;
  const view = viewer.getView ? Array.prototype.slice.call(viewer.getView()) : null;
  const look = viewer.lookingAt
    ? [viewer.lookingAt.x, viewer.lookingAt.y, viewer.lookingAt.z] : null;
  const atoms = Object.keys(MC.atomStyles).map(function (key) {
    const s = MC.atomStyles[key];
    return { model: s.model, index: s.index, color: s.color, radius: s.radius };
  });
  const picks = (MC.pickAtoms || []).map(function (a) {
    return { model: a.model, index: a.index };
  });
  return {
    format: "mcta-view",
    version: 1,
    source: MC.baseName || "",
    saved: new Date().toISOString(),
    view: { matrix: view, lookingAt: look, ortho: !!MC.ortho, frame: MC.index || 0 },
    cellOrigin: Object.assign({}, molCellOffset()),
    style: {
      bondRadius: molBondRadius,
      bondColor: molBondColor,
      bondOrder: molBondOrderOverride ? molBondOrder : "auto",
      bondOrderOverride: molBondOrderOverride,
      atomRadius: molAtomRadius,
      atomColor: molAtomColor,
      atomsVisible: molAtomsVisible,
      bondsVisible: molBondsVisible,
      depthCue: molDepthCue,
      cell: {
        radius: molCellStyle.radius, dashed: molCellStyle.dashed, visible: molCellStyle.visible,
        repeat: molCellStyle.repeat.slice(),
        wrapMode: molCellStyle.wrapMode,
        dashPattern: molCellStyle.dashPattern,
        color: molCellStyle.color, labels: molCellStyle.labels,
        fontSize: molCellStyle.fontSize, axesVisible: molAxisVisible
      },
      axis: {
        radius: molAxisStyle.radius, headRatio: molAxisStyle.headRatio,
        opacity: molAxisStyle.opacity,
        length: molAxisStyle.length, fontSize: molAxisStyle.fontSize,
        fontFamily: molAxisStyle.fontFamily,
        colors: molAxisStyle.colors.slice()
      },
      measure: {
        fontSize: molMeasureStyle.fontSize, fontColor: molMeasureStyle.fontColor,
        fontFamily: molMeasureStyle.fontFamily,
        lineRadius: molMeasureStyle.lineRadius, lineColor: molMeasureStyle.lineColor,
        lineDashed: molMeasureStyle.lineDashed, lineDashPattern: molMeasureStyle.lineDashPattern,
        lineDashLength: molMeasureStyle.lineDashLength, lineGapLength: molMeasureStyle.lineGapLength
      },
      iso: {
        opacity: molIsoOpacity, posValue: molIsoPosValue, negValue: molIsoNegValue,
        posColor: molIsoPosColor, negColor: molIsoNegColor
      },
      gizmoPos: molGizmoPos ? { left: molGizmoPos.left, top: molGizmoPos.top } : null
    },
    atoms: atoms,
    bonds: Object.keys(MC.bondStyles || {}).map(function (key) {
      const s = MC.bondStyles[key];
      const order = molBondOrderSetting(s);
      return { model: s.model, a: s.a, b: s.b, radius: s.radius,
               color: s.color, order: order,
               style: molBondStyleMode(s), dashed: typeof order === "number" && molBondIsDashed(order),
               baseOrder: s.baseOrder };
    }),
    atomChanges: {
      // 原子移动/删除/改元素在存档时也写回结构文件；structureWritten 标记写回结果。
      moves: Object.keys(MC.atomEdits || {}).map(function (k) {
        const parts = k.split(":"), p = MC.atomEdits[k];
        // MC.atomEdits 恒为笛卡尔坐标(Å)，coord 字段供外部存档/回放明确坐标系。
        return { model: Number(parts[0]), index: Number(parts[1]),
                 x: p.x, y: p.y, z: p.z, coord: "cart" };
      }),
      deletions: Object.keys(MC.atomDeleted || {}).map(function (k) {
        const parts = k.split(":");
        return { model: Number(parts[0]), index: Number(parts[1]) };
      }),
      elements: Object.keys(MC.atomElementChanges || {}).map(function (k) {
        const parts = k.split(":");
        return { model: Number(parts[0]), index: Number(parts[1]), elem: MC.atomElementChanges[k] };
      }),
      additions: (MC.atomAdditions || []).map(function (a) {
        // fx/fy/fz 恒为晶格分数坐标；index 为插入后的原胞序号，便于外部存档回放对齐。
        return { model: a.model || 0, index: a.index, elem: a.elem,
                 fx: a.fx, fy: a.fy, fz: a.fz, coord: "frac" };
      }),
      fixed: Object.keys(MC.atomFixed || {}).map(function (k) {
        const parts = k.split(":"), f = MC.atomFixed[k];
        return { model: Number(parts[0]), index: Number(parts[1]),
                 x: !!f.x, y: !!f.y, z: !!f.z };
      }),
      structureWritten: false
    },
    picks: picks,
    pickBonds: (MC.pickBonds || []).map(function (b) {
      return { model: b.model, a: b.a, b: b.b };
    }),
    measureMode: !!MC.measureMode
  };
}

// 显示类改动（视角/投影/帧/样式/原子颜色/选中/测量等）实时写回 <结构>_mcta.json。
// 与“存档”的区别：只写 JSON，不写回结构文件、不弹提示、不把浮窗标为未保存；
// 增减原子/键等结构改动仍需点击“存档”写回结构文件。
let molAutoSaveTimer = null;
function molAutoSaveArchive(immediate) {
  if (!MC || !MC.viewDirtyArmed || !MC.viewer) return;
  const mc = MC;
  const path = molArchivePath(mc.sourcePath || state.viewing || mc.baseName || "structure");
  const run = function () {
    molAutoSaveTimer = null;
    if (MC !== mc || !mc.viewer) return;
    const stateObj = molCaptureArchive();
    if (!stateObj) return;
    // 自动保存只写显示状态：未点“存档”写回结构文件的原子增删等改动不能混进 JSON，
    // 否则关闭时选“不保存”后再次打开仍会被 molApplyArchive 回放。
    const committed = mc.archive && mc.archive.atomChanges;
    stateObj.atomChanges = committed
      ? JSON.parse(JSON.stringify(committed))
      : { moves: [], deletions: [], elements: [], additions: [], fixed: [], structureWritten: true };
    api("/api/file", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({path: path, text: JSON.stringify(stateObj, null, 2)})
    }).then(function () {
      if (MC === mc) mc.archive = stateObj;
    }).catch(function (err) {
      console.warn("自动保存视图失败", err);
    });
  };
  if (molAutoSaveTimer) { clearTimeout(molAutoSaveTimer); molAutoSaveTimer = null; }
  // 连续拖动/滑杆输入合并为一次写入；松手与关闭浮窗时立即落盘。
  if (immediate) run();
  else molAutoSaveTimer = setTimeout(run, 350);
}

// 通用"另存为"弹窗 — 既可以由用户点击按钮主动打开，也可以由关闭浮窗时的
// "格式不支持固定原子"警告被动打开。
// opts = { title, showNote, noteText, defaultFormat, defaultName, fixedFlags, sourcePath, forceFixableOnly }
//   forceFixableOnly: true 时格式下拉只显示 VASP/xsd/xtd（用于关闭浮窗警告），
//     默认 false — 根据 fixedFlags 是否有固定原子自动决定。
var MOL_SAVE_AS_FORMATS_FIXABLE = [
  { value: "vasp", label: "VASP" },
  { value: "xsd",  label: "xsd" },
  { value: "xtd",  label: "xtd" }
];
var MOL_SAVE_AS_FORMATS_ALL = [
  { value: "vasp",   label: "VASP" },
  { value: "cif",    label: "cif" },
  { value: "xyz",    label: "xyz" },
  { value: "pdb",    label: "pdb" },
  { value: "xsd",    label: "xsd" },
  { value: "xtd",    label: "xtd" }
];

// 收集当前未写回结构文件的编辑（移动/删除/改元素/新增/晶胞）。
// /api/structure/edit 与 /api/structure/saveas 共用同一套字段；另存为带上它
// 才能保存“当前看到的结构”，而不是磁盘上未修改的源文件。
function molPendingEditPayload() {
  const moves = Object.keys(MC.atomEdits || {}).map(function (k) {
    const parts = k.split(":"), p = MC.atomEdits[k];
    return { index: Number(parts[1]), x: p.x, y: p.y, z: p.z, coord: "cart" };
  });
  const deletions = Object.keys(MC.atomDeleted || {}).map(function (k) {
    return Number(k.split(":")[1]);
  });
  const elements = Object.keys(MC.atomElementChanges || {}).map(function (k) {
    const parts = k.split(":");
    return { index: Number(parts[1]), elem: MC.atomElementChanges[k] };
  });
  const additions = (MC.atomAdditions || []).map(function (a) {
    // 写回接口显式声明分数坐标，避免把 f 值当笛卡尔 Å 写进结构文件。
    return { elem: a.elem, index: a.index, fx: a.fx, fy: a.fy, fz: a.fz, coord: "frac" };
  });
  return {
    moves: moves, deletions: deletions, elements: elements, additions: additions,
    cell: MC.cell ? MC.cell.map(function (v) { return v.slice(); }) : null
  };
}

async function molOpenSaveAsDialog(opts) {
  opts = opts || {};
  var box = $("molSaveAsBox");
  var titleEl = $("molSaveAsTitle");
  var note = $("molSaveAsNote");
  var fmtSelect = $("molSaveAsFormat");
  var input = $("molSaveAsName");

  if (titleEl) titleEl.textContent = opts.title || tx("另存为");
  if (opts.showNote && opts.noteText) {
    note.textContent = opts.noteText;
    note.style.display = "";
  } else {
    note.textContent = "";
    note.style.display = "none";
  }

  // 格式选项：有 fixed 或 forceFixableOnly → 只显示能存固定原子的三种；
  // 否则显示所有常用格式。
  var hasAnyFixed = (opts.fixedFlags || []).some(function (f) { return f && (f.x || f.y || f.z); });
  var formats = (opts.forceFixableOnly || hasAnyFixed)
    ? MOL_SAVE_AS_FORMATS_FIXABLE : MOL_SAVE_AS_FORMATS_ALL;
  fmtSelect.innerHTML = "";
  formats.forEach(function (f) {
    var opt = document.createElement("option");
    opt.value = f.value; opt.textContent = f.label;
    fmtSelect.appendChild(opt);
  });

  fmtSelect.value = opts.defaultFormat || "vasp";
  input.value = opts.defaultName || (fmtSelect.value === "vasp" ? "POSCAR" :
    ((MC.baseName || "structure").replace(/\.[^.]+$/, "") + "." + fmtSelect.value));

  fmtSelect.onchange = function () {
    var v = fmtSelect.value;
    var baseNoExt = (MC.baseName || "structure").replace(/\.[^.]+$/, "");
    if (v === "vasp") input.value = "POSCAR";
    else input.value = baseNoExt + "." + v;
    input.focus();
    input.setSelectionRange(0, input.value.length);
  };

  return await new Promise(function (resolve) {
    var closeSaveAs = function () { box.classList.add("hidden"); };
    var sourcePath = opts.sourcePath || MC.sourcePath || state.viewing || MC.baseName;
    var fixedFlags = opts.fixedFlags || null;
    var onSave = async function () {
      var val = input.value.trim();
      if (!val) { closeSaveAs(); resolve(false); return; }
      // 另存为保存当前显示状态：带上尚未写回源文件的原子编辑与固定标记。
      var body = molPendingEditPayload();
      body.path = sourcePath;
      body.out = val;
      if (fixedFlags) body.fixed = fixedFlags;
      try {
        await api("/api/structure/saveas", {
          method: "POST", headers: {"Content-Type": "application/json"},
          body: JSON.stringify(body)
        });
        toast(tx("已另存为") + " " + val, false);
      } catch (err) {
        toast(tx("另存失败") + "：" + err.message, true);
        closeSaveAs();
        resolve(false);
        return;
      }
      closeSaveAs();
      resolve(true);
    };
    var onCancel = function () { closeSaveAs(); resolve(false); };
    $("molSaveAsOk").onclick = onSave;
    $("molSaveAsCancel").onclick = onCancel;
    input.onkeydown = function (ev) {
      if (ev.key === "Enter") { ev.preventDefault(); onSave(); }
      else if (ev.key === "Escape") { onCancel(); }
    };
    box.classList.remove("hidden");
    input.focus();
    input.setSelectionRange(0, input.value.length);
  });
}

// 从 MC.atomFixed 字典收集成 saveas/edit 接口需要的数组格式。
// 没打开结构时返回空列表；有固定原子时返回对应下标的 {x,y,z}。
function molCollectFixedFlags() {
  var frames = (MC.sourceFrames && MC.sourceFrames[0]) || [];
  if (!frames.length) return [];
  return frames.map(function (a, i) {
    var f = MC.atomFixed[molSelKey(0, i)];
    return f ? { x: !!f.x, y: !!f.y, z: !!f.z } : null;
  });
}

// 关闭浮窗时检查：cif/xyz 等无法记录 fixed + 用户有固定原子 → 提示另存为。
// 返回 true 表示用户可以继续（点取消或保存成功）；false 表示用户取消保存。
async function molPromptSaveAsForFixed() {
  var fixableExts = [".xsd", ".xtd", ".vasp", ".poscar", ".contcar"];
  var vaspKeys = ["POSCAR", "CONTCAR", "SPOSCAR"];
  var sourceName = MC.baseName || "";
  if (!sourceName) return true;
  var sourceUpper = sourceName.toUpperCase();
  var dotIdx = sourceName.lastIndexOf(".");
  var sourceExt = dotIdx >= 0 ? sourceName.substring(dotIdx).toLowerCase() : "";
  var canRecordFixed;
  if (sourceExt) {
    canRecordFixed = fixableExts.indexOf(sourceExt) >= 0;
  } else {
    canRecordFixed = vaspKeys.some(function (k) { return sourceUpper.indexOf(k) >= 0; });
  }
  var hasFixedAtoms = Object.keys(MC.atomFixed || {}).some(function (k) {
    var f = MC.atomFixed[k]; return f && (f.x || f.y || f.z);
  });
  if (canRecordFixed || !hasFixedAtoms) return true;

  var saveFixed = molCollectFixedFlags();
  var baseNoExt = sourceName.replace(/\.[^.]+$/, "");
  var ok = await molOpenSaveAsDialog({
    title: tx("另存为支持固定原子的格式"),
    showNote: true,
    noteText: tx("当前格式不能保存固定原子"),
    defaultFormat: "vasp",
    defaultName: "POSCAR",
    fixedFlags: saveFixed,
    sourcePath: MC.sourcePath || state.viewing || sourceName,
  });
  return true;  // 不管用户点保存还是取消，关闭弹窗后都允许继续
}

async function molSaveArchive(anchor) {
  if (!MC.viewer) { toast(tx("尚未打开结构"), true, anchor); return false; }
  // 取消尚未落盘的自动保存，避免与本次存档重复写同一份 JSON。
  if (molAutoSaveTimer) { clearTimeout(molAutoSaveTimer); molAutoSaveTimer = null; }
  const path = molArchivePath(MC.sourcePath || state.viewing || MC.baseName || "structure");
  const stateObj = molCaptureArchive();
  let jsonWritePhase = false;
  let fixed = null;
  try {
    const editKeys = Object.keys(MC.atomEdits || {});
    const delKeys = Object.keys(MC.atomDeleted || {});
    const addKeys = MC.atomAdditions || [];
    const elemKeys = Object.keys(MC.atomElementChanges || {});
    const fixKeys = Object.keys(MC.atomFixed || {});
    // Selective dynamics 标志按最终原子顺序传给后端：后端写完其它编辑后再按下标贴 T/F。
    fixed = ((MC.sourceFrames && MC.sourceFrames[0]) || []).map(function (a, i) {
      const f = MC.atomFixed[molSelKey(0, i)];
      return f ? { x: !!f.x, y: !!f.y, z: !!f.z } : null;
    });
    if ((editKeys.length || delKeys.length || addKeys.length || elemKeys.length ||
         fixKeys.length || MC.fixDirty) && MC.sourcePath) {
      const moves = editKeys.map(function (k) {
        const parts = k.split(":"); const p = MC.atomEdits[k];
        return { index: Number(parts[1]), x: p.x, y: p.y, z: p.z, coord: "cart" };
      });
      const deletions = delKeys.map(function (k) { return Number(k.split(":")[1]); });
      const elements = elemKeys.map(function (k) {
        const parts = k.split(":");
        return { index: Number(parts[1]), elem: MC.atomElementChanges[k] };
      });
      const additions = addKeys.map(function (a) {
        // 写回接口同样显式声明分数坐标，避免把 f 值当笛卡尔 Å 写进结构文件。
        return { elem: a.elem, index: a.index, fx: a.fx, fy: a.fy, fz: a.fz,
                 coord: "frac" };
      });
      await api("/api/structure/edit", {
        method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({ path: MC.sourcePath, moves: moves, deletions: deletions,
                               elements: elements, additions: additions, fixed: fixed,
                               cell: MC.cell ? MC.cell.map(function (v) { return v.slice(); }) : null })
      });
      MC.atomEdits = {}; MC.atomDeleted = {}; MC.atomAdditions = []; MC.atomElementChanges = {};
      MC.fixDirty = false;
      MC.atomHistory = { undo: [], redo: [] };
      molSyncAtomEditButtons();
      stateObj.atomChanges.structureWritten = true;
    }
    jsonWritePhase = true;
    await api("/api/file", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify({path: path, text: JSON.stringify(stateObj, null, 2)})
    });
    MC.archive = stateObj;
    const mask = maskOf("molView");
    if (mask) clearDirty(mask);
    setMolArchiveEnabled(false);

    toast(tx("已存档") + " " + path, false, anchor);
    return true;
  } catch (err) {
    // 只有写回结构文件本身失败且补权限无效时才弹“另存为”；
    // 后面的 *_mcta.json 只是状态存档，失败时按普通错误处理。
    if (err.code === "READONLY_SAVE_AS" && !jsonWritePhase) {
      toast(tx("文件只读且无法添加写权限"), true, anchor);
      var sourceName = MC.baseName || "";
      var defaultFormat = "vasp";
      if (/\.xsd$/i.test(sourceName)) defaultFormat = "xsd";
      else if (/\.xtd$/i.test(sourceName)) defaultFormat = "xtd";
      var savedAs = await molOpenSaveAsDialog({
        title: tx("只读文件无法添加写权限，是否另存为？"),
        showNote: true,
        noteText: tx("文件只读且无法添加写权限"),
        defaultFormat: defaultFormat,
        fixedFlags: fixed,
        sourcePath: MC.sourcePath || state.viewing || MC.baseName
      });
      if (savedAs) {
        MC.atomEdits = {}; MC.atomDeleted = {}; MC.atomAdditions = []; MC.atomElementChanges = {};
        MC.fixDirty = false;
        MC.atomHistory = { undo: [], redo: [] };
        molSyncAtomEditButtons();
        var savedMask = maskOf("molView");
        if (savedMask) clearDirty(savedMask);
        setMolArchiveEnabled(false);
        return true;
      }
      toast(tx("已取消另存为"), true, anchor);
      return false;
    }
    toast(err.message, true, anchor);
    return false;
  }
}

// 读取存档（读取失败/不存在时静默按默认显示）。
async function molLoadArchive(path) {
  if (!path) return null;
  try {
    const data = await api("/api/file?path=" + q(path));
    if (data && data.kind === "text" && typeof data.text === "string") {
      const arc = JSON.parse(data.text);
      if (arc && arc.format === "mcta-view" && arc.view) return arc;
    }
  } catch (err) { /* 无存档或格式无效：忽略 */ }
  return null;
}

// 把存档中的操作应用到当前已加载的结构上。
function molApplyArchive(arc) {
  if (!arc || !MC.viewer) return;
  // 每个字段都单独做类型校验并跳过不识别项，损坏的存档不会中断整批恢复。
  const style = (arc.style && typeof arc.style === "object") ? arc.style : {};
  const atomChanges = (arc.atomChanges && typeof arc.atomChanges === "object") ? arc.atomChanges : {};
  if (arc.cellOrigin && [arc.cellOrigin.x, arc.cellOrigin.y, arc.cellOrigin.z].every(function (n) {
    return typeof n === "number" && isFinite(n);
  })) MC.cellOrigin = {
    x: arc.cellOrigin.x, y: arc.cellOrigin.y, z: arc.cellOrigin.z
  };
  // 存档可能把键级改成 1.5；先清空基准键级，按当前模型重新记录原键级。
  MC.bondBaseOrders = {};
  if (typeof style.bondRadius === "number") molBondRadius = style.bondRadius;
  if (typeof style.bondColor === "string") molBondColor = style.bondColor;
  // 键级只接受数字或 "auto"；缺省按“自动”处理。
  molBondOrder = 1;
  molBondOrderOverride = false;
  if (style.bondOrder === "auto") {
    molBondOrderOverride = false;
  } else if (typeof style.bondOrder === "number") {
    const n = molClampBondOrder(style.bondOrder);
    if (n !== null) { molBondOrder = n; molBondOrderOverride = true; }
  }
  if (typeof style.atomRadius === "number") molAtomRadius = style.atomRadius;
  if (typeof style.atomColor === "string") molAtomColor = style.atomColor;
  if (typeof style.atomsVisible === "boolean") molAtomsVisible = style.atomsVisible;
  if (typeof style.bondsVisible === "boolean") molBondsVisible = style.bondsVisible;
  if (typeof style.depthCue === "number") molDepthCue = style.depthCue;
  const cell = style.cell || {};
  if (typeof cell.radius === "number") molCellStyle.radius = cell.radius;
  if (typeof cell.dashed === "boolean") molCellStyle.dashed = cell.dashed;
  if (typeof cell.visible === "boolean") molCellStyle.visible = cell.visible;
  if (Array.isArray(cell.repeat) && cell.repeat.length === 3) {
    molCellStyle.repeat = [0, 1, 2].map(function (i) {
      const n = Math.round(Number(cell.repeat[i]) || 1);
      return Math.max(1, Math.min(MOL_CELL_REPEAT_MAX, n));
    });
  }
  if (typeof cell.dashPattern === "string" &&
      MOL_CELL_DASH_PATTERNS.some(function (x) { return x.key === cell.dashPattern; })) {
    molCellStyle.dashPattern = cell.dashPattern;
  } else if (typeof cell.dashLength === "number") {
    molCellStyle.dashPattern = molNearestCellDashPattern(cell.dashLength, cell.gapLength);
  }
  if (typeof cell.color === "string") molCellStyle.color = cell.color;
  if (typeof cell.labels === "boolean") molCellStyle.labels = cell.labels;
  if (typeof cell.fontSize === "number") molCellStyle.fontSize = cell.fontSize;
  if (cell.wrapMode === "inside" || cell.wrapMode === "as-is") molCellStyle.wrapMode = cell.wrapMode;
  if (typeof cell.axesVisible === "boolean") molAxisVisible = cell.axesVisible;
  const axis = style.axis || {};
  ["radius", "headRatio", "opacity", "length"].forEach(function (k) {
    if (typeof axis[k] === "number") molAxisStyle[k] = axis[k];
  });
  if (typeof axis.fontSize === "number") molAxisStyle.fontSize = axis.fontSize;
  if (Array.isArray(axis.colors) && axis.colors.length === 3) molAxisStyle.colors = axis.colors.slice();
  if (typeof axis.fontFamily === "string") molAxisStyle.fontFamily = molNormalizeFontFamily(axis.fontFamily);
  const measure = style.measure || {};
  if (typeof measure.fontSize === "number") molMeasureStyle.fontSize = measure.fontSize;
  if (typeof measure.fontColor === "string") molMeasureStyle.fontColor = measure.fontColor;
  if (typeof measure.fontFamily === "string") molMeasureStyle.fontFamily = molNormalizeFontFamily(measure.fontFamily);
  if (typeof measure.lineRadius === "number") molMeasureStyle.lineRadius = measure.lineRadius;
  if (typeof measure.lineColor === "string") molMeasureStyle.lineColor = measure.lineColor;
  if (typeof measure.lineDashed === "boolean") molMeasureStyle.lineDashed = measure.lineDashed;
  if (typeof measure.lineDashPattern === "string" &&
      MOL_CELL_DASH_PATTERNS.some(function (x) { return x.key === measure.lineDashPattern; })) {
    molMeasureStyle.lineDashPattern = measure.lineDashPattern;
  } else if (typeof measure.lineDashLength === "number") {
    molMeasureStyle.lineDashPattern = molNearestCellDashPattern(measure.lineDashLength, measure.lineGapLength);
  }
  if (typeof measure.lineDashLength === "number") molMeasureStyle.lineDashLength = measure.lineDashLength;
  if (typeof measure.lineGapLength === "number") molMeasureStyle.lineGapLength = measure.lineGapLength;
  const iso = style.iso || {};
  if (typeof iso.posColor === "string") molIsoPosColor = iso.posColor;
  if (typeof iso.negColor === "string") molIsoNegColor = iso.negColor;
  if (typeof iso.opacity === "number") {
    molIsoOpacity = Math.min(1, Math.max(0.05, iso.opacity));
  }
  if (typeof iso.posValue === "number") {
    const f = MOL_STYLE_FIELDS.find(function (x) { return x.key === "IsoPos"; });
    molIsoPosValue = Math.min(f ? f.max : Infinity, Math.max(f ? f.min : 0, iso.posValue));
  }
  if (typeof iso.negValue === "number") {
    const f = MOL_STYLE_FIELDS.find(function (x) { return x.key === "IsoNeg"; });
    molIsoNegValue = Math.min(f ? f.max : Infinity, Math.max(f ? f.min : 0, iso.negValue));
  }
  if (style.gizmoPos && typeof style.gizmoPos.left === "number") {
    molGizmoPos = { left: style.gizmoPos.left, top: style.gizmoPos.top };
  }
  // 恢复全局样式到 viewer（扩胞重建后需再叠加一次全局原子样式）
  molApplyDepthCue();
  molApplyBondRadius();
  molApplyVisibility();
  if (MC.cell) {
    molApplySupercellModel();
    molRedrawCell();
  }
  molApplyGlobalAtomStyle();
  molDrawAxisGizmo();
  molSyncStyleFields();
  if (MC.volume) updateMolIsosurface();
  // 恢复逐原子颜色/大小覆盖
  MC.atomStyles = {};
  (Array.isArray(arc.atoms) ? arc.atoms : []).forEach(function (o) {
    if (!o || typeof o !== "object" || !Number.isInteger(o.index)) return;
    const sel = { index: o.index };
    if (o.model !== undefined) sel.model = o.model;
    const color = typeof o.color === "string" ? o.color : molDefaultColor("");
    const radius = typeof o.radius === "number" ? o.radius : molDefaultRadius("");
    MC.viewer.addStyle(sel, { sphere: { color: color, radius: radius } });  // sel 不含 frame，跨帧生效
    MC.atomStyles[molAtomKey(sel)] = {
      model: o.model, index: o.index, color: color, radius: radius
    };
  });
  // 恢复逐键颜色/键粗/键级覆盖
  MC.bondStyles = {};
  (Array.isArray(arc.bonds) ? arc.bonds : []).forEach(function (o) {
    if (!o || typeof o !== "object" || !Number.isInteger(o.a) || !Number.isInteger(o.b)) return;
    const bond = { model: o.model, a: o.a, b: o.b };
    const st = molBondStyle(bond);
    if (typeof o.radius === "number") st.radius = o.radius;
    if (typeof o.color === "string") st.color = o.color;
    if (o.order === "auto") {
      st.order = "auto";
    } else     if (typeof o.order === "number") {
      const n = molClampBondOrder(o.order);
      if (n !== null) st.order = n;
    }
    if (typeof o.baseOrder === "number") st.baseOrder = o.baseOrder;
    molApplyBondStyle(bond);
  });
  molRebuildBondPickShapes();
  // 恢复投影与帧
  const view = arc.view || {};
  if (typeof view.ortho === "boolean") molSetProjection(view.ortho);
  if (MC.frames > 0 && Number.isInteger(view.frame)) {
    MC.index = Math.max(0, Math.min(MC.frames - 1, view.frame));
    MC.viewer.setFrame(MC.index);
    $("molRange").value = String(MC.index);
    molLabel();
  }
  // 恢复旋转/平移/缩放
  if (Array.isArray(view.matrix) && view.matrix.length === 8 && MC.viewer.setView) {
    MC.viewer.setView(view.matrix);
  }
  if (Array.isArray(view.lookingAt) && view.lookingAt.length === 3 && MC.viewer.lookingAt) {
    MC.viewer.lookingAt.x = view.lookingAt[0];
    MC.viewer.lookingAt.y = view.lookingAt[1];
    MC.viewer.lookingAt.z = view.lookingAt[2];
    if (MC.viewer.camera && MC.viewer.camera.lookAt) MC.viewer.camera.lookAt(MC.viewer.lookingAt);
  }
  // 恢复标注与测量模式；旧存档没有 measureMode 时按是否存在选中项回退为开启。
  const savedAtoms = Array.isArray(arc.picks) ? arc.picks : [];
  const savedBonds = Array.isArray(arc.pickBonds) ? arc.pickBonds : [];
  MC.measureMode = typeof arc.measureMode === "boolean"
    ? !!arc.measureMode : (savedAtoms.length > 0 || savedBonds.length > 0);
  molSyncMeasureButton();
  MC.pickAtoms = [];
  MC.pickBonds = [];
  if (MC.measureMode) {
    savedAtoms.forEach(function (p) {
      if (!p || typeof p !== "object" || !Number.isInteger(p.index)) return;
      let sel = { index: p.index };
      if (p.model !== undefined) sel.model = p.model;
      let atoms = [];
      try { atoms = MC.viewer.selectedAtoms ? MC.viewer.selectedAtoms(sel) : []; } catch (err) { atoms = []; }
      if (atoms && atoms.length) MC.pickAtoms.push(atoms[0]);
    });
    savedBonds.forEach(function (b) {
      if (!b || typeof b !== "object" || !Number.isInteger(b.a) || !Number.isInteger(b.b)) return;
      const low = molFindAtomByIndex(b.model, b.a);
      const other = molFindAtomByIndex(b.model, b.b);
      if (low && other) MC.pickBonds.push({ model: b.model, a: b.a, b: b.b });
    });
  }
  // 固定标志：
  // - 结构文件能记录 fixed (.xsd/.xtd/.vasp/裸 POSCAR/CONTCAR/SPOSCAR) → 用结构文件
  // - 其他格式 (.cif/.xyz/.pdb 等) → 用 JSON 存档里的 fixed
  // 注意：按文件名判断 VASP 只在**无扩展名**时生效；像 POSCAR.cif 这种 stem 含
  // POSCAR 但实际是 CIF 的文件无法记录固定，必须回退到 JSON 存档。
  var CAN_RECORD_FIXED = [".xsd", ".xtd", ".vasp", ".poscar"];
  var VASP_KEYS = ["POSCAR", "CONTCAR", "SPOSCAR"];
  var srcName = (MC.baseName || "").toUpperCase();
  var srcExt = (MC.baseName.slice(MC.baseName.lastIndexOf(".")) || "").toLowerCase();
  var canRecord = CAN_RECORD_FIXED.indexOf(srcExt) >= 0 ||
                  (!srcExt && VASP_KEYS.some(function (k) { return srcName.indexOf(k) >= 0; }));
  if (!canRecord && Array.isArray(atomChanges.fixed)) {
    // cif/xyz/pdb 等 → 用 JSON 存档的 fixed
    atomChanges.fixed.forEach(function (o) {
      if (!o || !Number.isInteger(o.index)) return;
      var k = molSelKey(o.model === undefined ? 0 : o.model, o.index);
      var f = { x: !!o.x, y: !!o.y, z: !!o.z };
      if (f.x || f.y || f.z) MC.atomFixed[k] = f;
    });
  }
  MC.fixDirty = !atomChanges.structureWritten;
  molDrawFixedLabels();
  // 原子修改：正常存档已写回结构文件，无需重放；若存档来自外部且结构文件未改，则按记录重放。
  if (!atomChanges.structureWritten) {
    MC.historySuspend = true;
    (Array.isArray(atomChanges.moves) ? atomChanges.moves : []).forEach(function (o) {
      if (!o || typeof o !== "object" || !Number.isInteger(o.index)) return;
      const pos = { x: Number(o.x) || 0, y: Number(o.y) || 0, z: Number(o.z) || 0 };
      // 旧存档缺省为笛卡尔；若声明分数坐标则按当前晶格换算成笛卡尔后再回放。
      const p = o.coord === "frac" && MC.cell ? molFracToCart([pos.x, pos.y, pos.z], MC.cell) : pos;
      if (!p) return;
      MC.atomEdits[molSelKey(o.model === undefined ? 0 : o.model, o.index)] = p;
    });
    (Array.isArray(atomChanges.deletions) ? atomChanges.deletions : []).forEach(function (o) {
      if (!o || typeof o !== "object" || !Number.isInteger(o.index)) return;
      MC.atomDeleted[molSelKey(o.model === undefined ? 0 : o.model, o.index)] = true;
    });
    (Array.isArray(atomChanges.elements) ? atomChanges.elements : []).forEach(function (o) {
      if (!o || typeof o !== "object" || !o.elem || !Number.isInteger(o.index)) return;
      const sel = { model: o.model === undefined ? 0 : o.model, index: o.index };
      const k = molSelKey(sel.model, sel.index);
      if (MC.atomDeleted[k]) return;
      MC.atomElementChanges[k] = o.elem;
      const a = molCurrentAtom(sel);
      if (!a) return;
      a.elem = o.elem;
      if (a.element !== undefined) a.element = o.elem;
      try {
        MC.viewer.addStyle(molSelectorAllFrames(a), {
          sphere: { color: molDefaultColor(o.elem), radius: molDefaultRadius(o.elem) }
        });
      } catch (err) { /* 忽略 */ }
    });
    (Array.isArray(atomChanges.additions) ? atomChanges.additions : []).forEach(function (o) {
      if (!o || typeof o !== "object" || !o.elem ||
          !Number.isFinite(o.fx) || !Number.isFinite(o.fy) || !Number.isFinite(o.fz)) return;
      // 新增记录始终是分数坐标（coord:"frac"）；若将来出现笛卡尔记录则先换算。
      const frac = o.coord === "cart" && MC.cell
        ? molCartToFrac({ x: o.fx, y: o.fy, z: o.fz }, MC.cell) : [o.fx, o.fy, o.fz];
      if (!frac) return;
      molAddAtomToModel(o.elem, frac, true);
    });
    if (Object.keys(MC.atomEdits).length || Object.keys(MC.atomDeleted).length ||
        Object.keys(MC.atomElementChanges).length || (atomChanges.additions || []).length) {
      molRedrawSelection();
    }
    MC.historySuspend = false;
  }
  molDrawMeasure();
  MC.viewer.render();
  molDrawAxisGizmo();
}

function molVolumeHasThreshold(sign, threshold) {
  const data = MC.volume && MC.volume.data;
  if (!data || !data.length) return false;
  for (let i = 0; i < data.length; i++) {
    if (sign > 0 ? data[i] >= threshold : data[i] <= -threshold) return true;
  }
  return false;
}
function updateMolIsosurface() {
  if (!MC.viewer || !MC.volume) return;
  [MC.isoShape, MC.isoNegShape].forEach(function (shape) {
    if (shape) MC.viewer.removeShape(shape);
  });
  MC.isoShape = null;
  MC.isoNegShape = null;
  const opacity = Number(molIsoOpacity);
  const posval = Math.abs(Number(molIsoPosValue));
  const negval = Math.abs(Number(molIsoNegValue));
  if (!Number.isFinite(opacity) || !Number.isFinite(posval) || !Number.isFinite(negval)) return;
  const base = { opacity: opacity, clickable: true, contextMenuEnabled: true };
  if (posval > 0 && molVolumeHasThreshold(1, posval)) {
    MC.isoShape = MC.viewer.addIsosurface(MC.volume, Object.assign({}, base, {
      isoval: posval, color: molIsoPosColor
    }));
    if (MC.isoShape) MC.isoShape._mctaIsoSign = 1;
  }
  if (negval > 0 && molVolumeHasThreshold(-1, negval)) {
    MC.isoNegShape = MC.viewer.addIsosurface(MC.volume, Object.assign({}, base, {
      isoval: -negval, color: molIsoNegColor
    }));
    if (MC.isoNegShape) MC.isoNegShape._mctaIsoSign = -1;
  }
  MC.viewer.render();
  molMarkViewDirty();
}

function configureMolDensity(data) {
  MC.volume = null;
  MC.isoShape = null;
  MC.isoNegShape = null;
  closeMolDensityPanels();
  const densityGroup = $("molDensityGroup");
  if (densityGroup) densityGroup.classList.add("hidden");
  molSyncExtraCtl();
  const groups = data.densities;
  if (!Array.isArray(groups) || !groups.length) return;
  setMolDensityKindItems(groups, 0);
  MC.volumeGroups = groups.map(function (g) {
    return {
      volume: new $3Dmol.VolumeData(g.cube, "cube"),
      options: g.options,
    };
  });
  switchMolDensityGroup(0);
  // 只有一组密度（例如只有总电荷密度、没有自旋密度）时无需切换，
  // 整个密度按钮栏都不显示，避免留下一个空工具栏。
  const canSwitchDensity = groups.length > 1;
  if (densityGroup) densityGroup.classList.toggle("hidden", !canSwitchDensity);
  molSyncExtraCtl();
}

function switchMolDensityGroup(index) {
  if (!MC.volumeGroups || !MC.volumeGroups[index]) return;
  MC.volume = MC.volumeGroups[index].volume;
  const options = MC.volumeGroups[index].options || {};
  const step = Math.max(Number(options.step) || 0, 1e-6);
  const posMax = Math.max(step, Number(options.max) || 0);
  const negMax = Math.max(step, -(Number(options.min) || 0));
  const raw = Math.abs(Number(options.value) || 0);
  const posDefault = Math.min(posMax, Math.max(step, raw || step));
  const negDefault = Math.min(negMax, Math.max(step, raw || step));
  molIsoOpacity = MOL_ISO_OPACITY_DEFAULT;
  molIsoPosValue = posDefault;
  molIsoNegValue = negDefault;
  const posField = MOL_STYLE_FIELDS.find(function (f) { return f.key === "IsoPos"; });
  const negField = MOL_STYLE_FIELDS.find(function (f) { return f.key === "IsoNeg"; });
  if (posField) {
    posField.min = step; posField.max = posMax; posField.step = step;
    posField.def = posDefault;
  }
  if (negField) {
    negField.min = step; negField.max = negMax; negField.step = step;
    negField.def = negDefault;
  }
  molSyncStyleFields();
  updateMolIsosurface();
  molSyncAtomEditButtons();
  molFillAtomPanel();
}

function closeMolDensityPanels() {
  document.querySelectorAll(".mol-density-panel.show").forEach(function (p) {
    p.classList.remove("show");
  });
  document.querySelectorAll(".mol-density-pop.active").forEach(function (b) {
    b.classList.remove("active");
  });
}

function setMolPlayerVisible(on) {
  const player = $("molPlayer");
  if (player) player.classList.toggle("hidden", !on);
  molSyncExtraCtl();
}

function closeStructure() {
  cancelMolLoad();
  molCancelPendingAdd();
  clearDirty($("molView"));
  setMolArchiveEnabled(false);
  stopMolPlay();
  molClearBondPickShapes();
  molHidePickPanel();
  molHideAtomPanel();
  if (MC.saveJob) closeMolSave();
  resetModalMax($("molView"));
  MC.frames = 0;
  MC.index = 0;
  MC.home = null;
  MC.baseName = "";
  MC.volume = null;
  MC.isoShape = null;
  MC.isoNegShape = null;
  MC.volumeGroups = null;
  closeMolDensityPanels();
  const densityGroup = $("molDensityGroup");
  if (densityGroup) densityGroup.classList.add("hidden");
  setMolPlayerVisible(false);
  molSyncAtomEditButtons();
  if (MC.viewer) {
    try { MC.viewer.clear(); } catch (err) { /* 忽略 */ }
    MC.viewer = null;
  }
  molClearMolCanvas($("molCanvas"));
  $("molView").classList.add("hidden");
  MC = freshMolCtx();
  molSyncPanButton();
  molSyncMeasureButton();
  activeMask = null;
  if (!anyViewerOpen() && state.viewing) state.viewing = null;
}

// 左键平移开关：捕获阶段接管拖动，避免 3Dmol 同时旋转。
// 长按 500ms 与右键等价：坐标轴 / 原子 / 键 / 空白都打开对应弹窗。
function molBindViewControls(host) {
  if (!host || host._mctaPanLongPress) return;
  host._mctaPanLongPress = true;
  let panDrag = null, press = null, selDrag = null, midDrag = null, pendingDown = null;
  let shortcutGuardTimer = null;
  host.addEventListener("pointerdown", function (ev) {
    // Shift+中键拖动用于移动选中原子；阻止中键自动滚动。
    if (ev.button === 1) {
      if (!ev.shiftKey || !(MC.selectedAtoms || []).length) return;
      ev.preventDefault(); ev.stopPropagation();
      midDrag = { cx: ev.clientX, cy: ev.clientY, before: molAtomCoordSnapshots() };
      try { host.setPointerCapture(ev.pointerId); } catch (err) {}
      return;
    }
    if (ev.button !== 0) return;
    if (ev.target && ev.target.closest && ev.target.closest(".zoom-ctl")) return;
    if (molPendingAdd) {
      ev.preventDefault(); ev.stopPropagation();
      MC.longPressHandled = true;
      if (ev.shiftKey) {
        // Shift+点击只退出连续添加模式，本次点击不做其它操作。
        molCancelPendingAdd();
        toast(tx("已退出连续添加"), false, $("molAddBonded"));
        setTimeout(function () { MC.longPressHandled = false; }, 0);
        return;
      }
      pendingDown = { x: ev.clientX, y: ev.clientY };
      try { host.setPointerCapture(ev.pointerId); } catch (err) {}
      return;
    }
    // 修饰键直接选择（无需先进入按钮模式）：Ctrl/⌘+点击=追加或取消原子；
    // Shift+拖动=框选原子；Ctrl/⌘+Shift+点击或拖动=选中键（多条累加，重复取消）。
    // 不按修饰键则只是普通点击，交给 3Dmol 原有交互；以上快捷键只高亮，不弹坐标面板。
    const ctrl = !!(ev.ctrlKey || ev.metaKey);
    const shift = !!ev.shiftKey;
    const shortcut = ctrl || shift;
    const bondMode = ctrl && shift;
    if (MC.selectMode || shortcut) {
      const box = !!shift;
      selDrag = { x: ev.pageX, y: ev.pageY, cx: ev.clientX, cy: ev.clientY,
                  dragging: false, box: box, shortcut: shortcut,
                  kind: bondMode ? "bond" : "atom",
                  additive: bondMode ? true : ctrl };
      if (box || shortcut) {
        ev.preventDefault(); ev.stopPropagation();
        try { host.setPointerCapture(ev.pointerId); } catch (err) {}
      }
      if (shortcut) {
        // 吞掉这次点击附带的 3Dmol 测量拾取，与按钮模式行为一致。
        MC.longPressHandled = true;
        clearTimeout(shortcutGuardTimer);
        shortcutGuardTimer = setTimeout(function () { MC.longPressHandled = false; }, 5000);
      }
      return;
    }
    if (MC.leftPan) {
      ev.preventDefault();
      ev.stopPropagation();
      panDrag = { x: ev.clientX, y: ev.clientY };
      try { host.setPointerCapture(ev.pointerId); } catch (err) {}
    }
    press = {
      x: ev.clientX, y: ev.clientY,
      pageX: ev.pageX, pageY: ev.pageY,
      target: ev.target,
      timer: setTimeout(function () {
        if (!press) return;
        MC.longPressHandled = true;
        // 长按之后浏览器会在 pointerup 再补一个 click；文档级“点击外部关闭弹窗”
        // 会把它当成普通点击而立刻关掉刚打开的菜单，这里先标记并吞掉那一次 click。
        MC.longPressClickGuard = true;
        panDrag = null;
        molOpenContextHere({
          target: press.target,
          clientX: press.x, clientY: press.y,
          pageX: press.pageX, pageY: press.pageY,
          preventDefault: function () {}, stopPropagation: function () {}
        });
        setTimeout(function () { MC.longPressHandled = false; }, 400);
        press = null;
      }, 500)
    };
  }, true);
  host.addEventListener("pointermove", function (ev) {
    if (pendingDown) return;
    if (midDrag) {
      ev.preventDefault(); ev.stopPropagation();
      molMoveSelectedByPixels(ev.clientX - midDrag.cx, ev.clientY - midDrag.cy, true);
      midDrag.cx = ev.clientX; midDrag.cy = ev.clientY;
      return;
    }
    if (selDrag) {
      if (Math.abs(ev.pageX - selDrag.x) > 4 || Math.abs(ev.pageY - selDrag.y) > 4) selDrag.dragging = true;
      if (selDrag.box) {
        ev.preventDefault(); ev.stopPropagation();
        if (selDrag.dragging) molSelectionBox(host, selDrag, ev);
      }
      return;
    }
    if (panDrag && MC.leftPan) {
      ev.preventDefault();
      ev.stopPropagation();
      const dx = ev.clientX - panDrag.x;
      const dy = ev.clientY - panDrag.y;
      panDrag.x = ev.clientX;
      panDrag.y = ev.clientY;
      if (MC.viewer && typeof MC.viewer.translateScene === "function") {
        MC.viewer.translateScene(dx, dy);
        MC.viewer.render();
        molDrawAxisGizmo();
        molRevealZoomCtl();
        molMarkViewDirty();
      }
    }
    if (press && (Math.abs(ev.clientX - press.x) > 8 || Math.abs(ev.clientY - press.y) > 8)) {
      clearTimeout(press.timer);
      press = null;
    }
  }, true);
  ["pointerup", "pointercancel"].forEach(function (name) {
    host.addEventListener(name, function (ev) {
      if (pendingDown) {
        const d = pendingDown; pendingDown = null;
        if (name === "pointerup" && Math.abs(ev.clientX - d.x) < 6 &&
            Math.abs(ev.clientY - d.y) < 6) {
          molApplyPendingAddAt(ev);
        }
        setTimeout(function () { MC.longPressHandled = false; }, 0);
        return;
      }
      if (midDrag) {
        molPushTransformHistory(midDrag.before);
        midDrag = null;
        if (MC.viewer) MC.viewer.render();
        return;
      }
      if (selDrag) {
        const d = selDrag; selDrag = null;
        molRemoveSelectionBox(host);
        if (d.shortcut) {
          clearTimeout(shortcutGuardTimer);
          shortcutGuardTimer = null;
          setTimeout(function () { MC.longPressHandled = false; }, 0);
        }
        if (name === "pointerup") {
          const opts = d.shortcut
            ? { silent: !MC.selectMode, additive: d.additive, kind: d.kind } : undefined;
          if (d.box && d.dragging) molBoxSelect(d, ev, opts);
          else if (!d.dragging) molClickSelect(ev, opts);
          // 普通左键拖动已交给 3Dmol 旋转视图，这里不处理选中。
        }
        return;
      }
      panDrag = null;
      if (press) { clearTimeout(press.timer); press = null; }
      if (name === "pointerup") {
        // click 仍在本次事件循环里派发；若长按没有补 click，兜底在下一轮清掉标记。
        if (MC.longPressClickGuard) setTimeout(function () { MC.longPressClickGuard = false; }, 0);
      } else {
        MC.longPressClickGuard = false;
      }
    }, true);
  });
}

function molDelay(ms, signal) {
  return new Promise(function (resolve, reject) {
    if (signal && signal.aborted) { reject(new DOMException("Aborted", "AbortError")); return; }
    const timer = setTimeout(resolve, ms);
    if (signal) {
      signal.addEventListener("abort", function () {
        clearTimeout(timer);
        reject(new DOMException("Aborted", "AbortError"));
      }, { once: true });
    }
  });
}

async function molLoadFullTrajectory(path, loadSeq, controller, anchor) {
  try {
    const full = await api("/api/structure?path=" + q(path) + "&frames=1",
                           undefined, controller ? controller.signal : undefined);
    if (loadSeq !== molLoadSeq || !MC.viewer || !full.xyz) return;
    const view = MC.viewer.getView();
    const look = MC.viewer.lookingAt ? MC.viewer.lookingAt.clone() : null;
    MC.viewer.clear();
    MC.viewer.addModelsAsFrames(full.xyz, "xyz");
    molApplyDefaultAtomStyle();
    if (full.cell) drawMolCell(full.cell);
    MC.viewer.setFrame(Math.min(MC.index || 0, (full.nframes || 1) - 1));
    if (view) MC.viewer.setView(view);
    if (look && MC.viewer.lookingAt) MC.viewer.setLookingAt(look);
    molApplyGlobalAtomStyle();
    molApplyBondRadius();
    molApplyVisibility();
    MC.viewer.render();
    molRebuildBondPickShapes();
    const loaded = molViewerModels();
    if (loaded.length && MC.cell) {
      const lm = loaded[0];
      MC.sourceFrames = (lm.frames && lm.frames.length) ? lm.frames.slice() : [lm.atoms || []];
      molApplySupercellModel();
      MC.viewer.render();
    }
    toast(tx("完整轨迹已加载"), false, anchor);
  } catch (err) {
    if (err && err.name === "AbortError") return;
    // 后台补全失败不影响已显示的首帧，不弹错误打断用户操作。
  }
}

async function openStructure(path, anchor) {
  // 取消尚未完成的加载；切换文件/关闭窗口后，旧响应到达时由序号拦截。
  cancelMolLoad();
  const loadSeq = molLoadSeq;
  const controller = (typeof AbortController !== "undefined") ? new AbortController() : null;
  molLoadAbort = controller;
  const mask = acquireMask("molView", "view:" + path);
  mask.dataset.dockTag = "3D";
  // 标记浮窗归属的加载序号：新请求复用它时会更新，旧请求据此判断是否被接管。
  mask.dataset.molLoadSeq = String(loadSeq);
  setMolArchiveEnabled(false);
  const loadBadge = $("molLoading");
  const cancelBtn = $("molCancelLoad");
  if (loadBadge) { loadBadge.textContent = tx("正在渲染…"); loadBadge.classList.remove("hidden"); }
  if (cancelBtn) {
    cancelBtn.title = tx("取消加载");
    cancelBtn.setAttribute("aria-label", tx("取消加载"));
    cancelBtn.classList.remove("hidden");
    cancelBtn.onclick = function () { cancelMolLoad(); closeStructure(); toast(tx("已取消加载")); };
  }
  if (typeof $3Dmol === "undefined") {
    toast("3Dmol 资源未加载，无法显示结构", true, anchor);
    return;
  }
  if (!hasWebGL()) {
    toast("当前浏览器不支持 WebGL，无法显示 3D 结构", true, anchor);
    return;
  }
  try {
    const host = $("molCanvas");
    // 先弹出浮窗并显示“正在渲染…”，与数据下载/解析并行，避免小文件也要等
    // 请求完成才出现窗口。仅当窗口此前隐藏时清理旧画面；复用已打开窗口时不打断。
    if (mask.classList.contains("hidden")) {
      if (MC.viewer) {
        try { MC.viewer.clear(); } catch (err) { /* 忽略 */ }
        MC.viewer = null;
      }
      molClearMolCanvas(host);
      mask.classList.remove("hidden");
    }
    let data = null;
    let partialTrajectory = false;
    let attempt = 0;
    while (true) {
      try {
        // 首屏只取 1 帧：大轨迹不必等完整 JSON 下载/解析完就能出画面。
        data = await api("/api/structure?path=" + q(path) + "&frames=1&limit=1",
                         undefined, controller ? controller.signal : undefined);
        break;
      } catch (err) {
        if (!err || err.status !== 429 || attempt >= 3 ||
            (controller && controller.signal.aborted)) throw err;
        attempt += 1;
        if (loadBadge) loadBadge.textContent = tx("排队中，稍后重试…");
        await molDelay((err.retryAfter || 2) * 1000,
                       controller ? controller.signal : null);
        if (loadSeq !== molLoadSeq) return;
      }
    }
    if (loadBadge) loadBadge.classList.add("hidden");
    if (cancelBtn) cancelBtn.classList.add("hidden");
    if (loadSeq !== molLoadSeq) return;  // 已被更新的请求取代
    state.viewing = path;
    MC.sourcePath = path;
    const many = (data.nframes || 1) > 1;
    $("molName").textContent = data.name + " · " + data.formula + " · " + fmtSize(data.size) + " · " + data.mtime;
    stopMolPlay();
    MC.frames = many ? data.nframes : 0;
    MC.index = 0;
    MC.cell = data.cell || null;
    MC.cellOrigin = { x: 0, y: 0, z: 0 };
    MC.atomStyles = {};
    MC.archive = null;
    MC.selectMode = false; MC.selectedAtoms = []; MC.selectShapes = []; MC.selectStyles = {};
    molHideAtomPanel();
    MC.atomEdits = {}; MC.atomDeleted = {}; MC.atomAdditions = []; MC.atomElementChanges = {};
    MC.atomFixed = {};
    MC.fixDirty = false;
    molClearLabels(MC.fixedLabels);
    (Array.isArray(data.fixed) ? data.fixed : []).forEach(function (f, i) {
      if (!f || !(f.x || f.y || f.z)) return;
      MC.atomFixed[molSelKey(0, i)] = { x: !!f.x, y: !!f.y, z: !!f.z };
    });
    MC.atomHistory = { undo: [], redo: [] };
    molSyncAtomEditButtons();
    molClearMeasure(true);
    molHidePickPanel();
    $("molView").classList.remove("hidden");
    if (MC.viewer) {
      try { MC.viewer.clear(); } catch (err) { /* 忽略 */ }
      MC.viewer = null;
    }
    molClearMolCanvas(host);
    await new Promise(function (resolve) { requestAnimationFrame(resolve); });
    if (loadSeq !== molLoadSeq) return;
    // upscale:false：让画布后备像素 = CSS 尺寸 × 真实 devicePixelRatio，
    // 与屏幕物理像素 1:1 对应；3Dmol 默认的 upscale 会强制按 2 倍渲染，
    // 在 125%/150% 缩放屏上被非整数缩小，边缘会发虚。
    MC.viewer = $3Dmol.createViewer($("molCanvas"),
      { backgroundAlpha: 0, antialias: true, upscale: false, orthographic: true });
    // 3Dmol 在 addStyle 里把 capDrawn 重置为 false；样式一变就会重新生成带 ROUND
    // 端帽的虚线几何。这里紧跟每次 addStyle 再关一次，避免某些键粗下端帽仍能显示。
    const baseAddStyle = MC.viewer.addStyle.bind(MC.viewer);
    MC.viewer.addStyle = function () {
      const out = baseAddStyle.apply(null, arguments);
      molSuppressBondCaps();
      return out;
    };
    // 晶格线/测量线/DOM 标签不属于 WebGL 渲染结果，每次视图变化后按最新相机重新投影。
    // 关键：3Dmol 的 rotate()/setView()/zoomTo()/拖拽内部走 show()，并不总是调用
    // render()，所以只在 render() 后重画会偶发“原子转了、晶格没转”。这里同时包住
    // show()，让所有视图变化都在同一帧内同步覆盖层（show → viewChangeCallback）。
    const baseRender = MC.viewer.render.bind(MC.viewer);
    MC.viewer.render = function () {
      // addStyle 每次都会把 capDrawn 重置为 false，这里在真正绘制前统一关掉键端帽。
      molSuppressBondCaps();
      // baseRender 内部会经过 setView() → show()，由 show 的包装统一同步覆盖层。
      return baseRender.apply(null, arguments);
    };
    const baseShow = MC.viewer.show.bind(MC.viewer);
    MC.viewer.show = function () {
      // show() 内部还会触发 viewChangeCallback；先置位重入保护，让钩子里的
      // 同步跳过，等 3Dmol 画完（矩阵最新）后由这里统一同步一次。
      _molOverlaySyncing = true;
      let out;
      try {
        out = baseShow.apply(null, arguments);
      } finally {
        _molOverlaySyncing = false;
      }
      molSyncViewOverlays();
      return out;
    };
    // viewChangeCallback 给不经过 show() 包装的路径（如链接视图）兜底。
    if (MC.viewer.setViewChangeCallback) {
      MC.viewer.setViewChangeCallback(function () {
        molSyncViewOverlays();
      });
    }
    // 深度雾强度由“样式设置”弹窗控制（0 关闭，1 最强）
    molApplyDepthCue();
    molSetProjection(true);
    if (many) {
      // 多帧轨迹：把全部帧放进同一个 model，setFrame 才能逐帧切换。
      // partial 时首屏只有 1 帧，先用 cif 出画面，完整轨迹在后台补齐。
      partialTrajectory = !!data.partial;
      if (partialTrajectory) MC.viewer.addModel(data.cif, "cif");
      else MC.viewer.addModelsAsFrames(data.xyz, "xyz");
      molApplyDefaultAtomStyle();
      if (data.cell) drawMolCell(data.cell);
      MC.viewer.setFrame(0);
      $("molRange").max = String(MC.frames - 1);
      setMolPlayerVisible(true);
      molLabel();
    } else {
      const model = MC.viewer.addModel(data.cif, "cif");
      MC.structureModel = model;
      molApplyDefaultAtomStyle();
      if (data.cell) drawMolCell(data.cell);
      setMolPlayerVisible(false);
    }
    // 若设置了全局原子大小/颜色，覆盖到新载入的结构（逐原子样式已在上面清空）。
    molApplyGlobalAtomStyle();
    // 保存原胞各帧作为扩胞基准，再按当前超晶胞数生成原生扩胞模型。
    const loaded = molViewerModels();
    if (loaded.length && MC.cell) {
      const lm = loaded[0];
      MC.sourceFrames = (lm.frames && lm.frames.length) ? lm.frames.slice() : [lm.atoms || []];
      molApplySupercellModel();
    }
    // 沿用用户设定的键粗（键型固定为原生 stick）
    molApplyBondRadius();
    molApplyVisibility();
    MC.viewer.zoomTo();
    MC.viewer.setClickable({}, true, molOnAtomClick);
    configureMolDensity(data);
    molSyncAtomEditButtons();
    // 每个新结构都从页面默认显示配置开始，不沿用上一个结构留下的键粗/键级/晶格/
    // 坐标轴/测量/逐原子与逐键样式等。必须在读取存档之前复位，若存在 _mcta.json
    // 再由 molApplyArchive 在其上逐字段覆盖；存档不存在或损坏则保持默认。
    molResetDisplayDefaults();
    // 记录“未应用任何存档”的初始相机，供“重置”回到无 json 的初始状态。
    // 必须在读取 _mcta.json 之前捕获，否则 home 会变成存档里的视图。
    MC.home = {
      view: MC.viewer.getView(),
      look: MC.viewer.lookingAt ? MC.viewer.lookingAt.clone() : null
    };
    MC.baseName = data.name || "structure";
    // 打开结构时先看同目录有无 <完整文件名>_mcta.json 存档；有则恢复其中记录的操作。
    const arc = await molLoadArchive(molArchivePath(path));
    if (loadSeq !== molLoadSeq) return;
    if (arc) {
      MC.archive = arc;
      molApplyArchive(arc);
    } else {
      // 无 _mcta.json 存档时，也要把结构文件（POSCAR 的 Selective dynamics /
      // XSD-XTD 的约束）里读出的固定原子画成锁标记；之前只有存档分支会重画，
      // 导致无存档时锁图标一直不显示。
      molDrawFixedLabels();
      MC.viewer.render();
      molDrawAxisGizmo();
    }
    molEnsureZoomCtl();
    molSyncZoomCtl();
    molRebuildBondPickShapes();
    // 加载阶段的样式/投影调用不算“视图调整”；此处开始记录用户改动。
    MC.viewDirtyArmed = true;
    if (!host._mctaViewDirty) {
      host._mctaViewDirty = true;
      host.addEventListener("pointerdown", function (ev) {
        if (ev.button !== 0 && ev.button !== 1) return;  // 左键旋转、中键平移都算视图调整
        if (ev.target && ev.target.closest && ev.target.closest(".mol-axis-gizmo")) return;
        molMarkViewDirty();
      }, true);
    }
    // 滚轮方向与 3Dmol 默认相反：向前滚缩小、向后滚放大。
    // 在容器上以捕获阶段拦截并阻止冒泡，屏蔽 3Dmol 绑定在画布上的滚轮处理。
    if (!host._mctaWheel) {
      host._mctaWheel = true;
      host.addEventListener("wheel", function (ev) {
        ev.preventDefault();
        ev.stopPropagation();
        if (!MC.viewer) { return; }
        molRevealZoomCtl();
        const cam = MC.viewer.rotationGroup.position;
        const span = 0.85 * (MC.viewer.CAMERA_Z - cam.z);
        const tick = Math.min(Math.abs(ev.deltaY) || 100, 300);
        cam.z += (ev.deltaY < 0 ? 1 : -1) * span * tick / 400;
        cam.z = MC.viewer.adjustZoomToLimits(cam.z);
        MC.viewer.show();
        molSyncZoomCtl();
        molMarkViewDirty();
      }, { passive: false, capture: true });
    }
    // 右键：命中原子打开原子样式、键打开键样式、坐标轴打开轴设置、空白处打开样式设置。
    if (!host._mctaContextMenu) {
      host._mctaContextMenu = true;
      host.addEventListener("contextmenu", molOpenContextHere);
    }
    molBindViewControls(host);
    if (partialTrajectory) {
      molLoadFullTrajectory(path, loadSeq, controller, anchor);
    }
  } catch (err) {
    if (loadBadge) loadBadge.classList.add("hidden");
    if (cancelBtn) cancelBtn.classList.add("hidden");
    if (err && err.name === "AbortError") {
      // 被新请求取代：若本浮窗仍是本请求提前弹出、且未被新请求接管，就关掉它，
      // 避免残留一个停在“正在渲染…”的空白窗口（取消按钮已自行 closeStructure）。
      if (loadSeq !== molLoadSeq && mask.dataset.molLoadSeq === String(loadSeq) &&
          !mask.classList.contains("hidden")) {
        mask.classList.add("hidden");
        if (activeMask === mask) {
          activeMask = null;
          if (!anyViewerOpen() && state.viewing) state.viewing = null;
        }
      }
      return;
    }
    if (loadSeq !== molLoadSeq) return;
    toast(err.message, true, anchor);
    closeStructure();
  }
}

function b64encode(text) {
  const bytes = new TextEncoder().encode(text);
  let binary = "";
  bytes.forEach(function (b) { binary += String.fromCharCode(b); });
  return btoa(binary);
}

function b64decode(text) {
  const binary = atob(text);
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i++) { bytes[i] = binary.charCodeAt(i); }
  return bytes;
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

function relFromBase(cwd, base) {
  if (!cwd || !base) return null;
  if (cwd === base) return "";
  const prefix = base.charAt(base.length - 1) === "/" ? base : base + "/";
  if (cwd.indexOf(prefix) !== 0) return null;
  return cwd.slice(prefix.length);
}

async function syncCwd() {
  if (!state.term) return;
  try {
    const data = await api("/api/term/cwd");
    if (!data.cwd || data.cwd === state.lastCwd) return;
    state.lastCwd = data.cwd;
    // 终端可以进入任意目录（如 /mnt/d）；服务端按终端 cwd 放行。
    if (data.cwd !== state.cwd) {
      // 页面导航发出的 cd 会跟随软链接得到真实路径；此时用发出 cd 时的
      // 逻辑路径刷新列表，目录上方仍显示相对路径而不是软链接目标。
      const logical = state.pendingTermCwd || data.cwd;
      state.pendingTermCwd = null;
      if (logical !== state.cwd) await load(logical, true);
    } else {
      state.pendingTermCwd = null;
    }
  } catch (err) { /* 忽略路径同步错误 */ }
}

// 把路径输入框的内容变成真实目录：先让终端 cd（保持页面与终端同步），
// 再交给 syncCwd 刷新列表；终端不可用时直接请求。
function sendTermInput(text) {
  if (!state.term) return Promise.reject(new Error("终端未连接"));
  return api("/api/term/input", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({data: b64encode(text), sid: SESSION_ID})
  });
}

// 页面切换目录前，先清掉终端里已输入但尚未回车的内容。
// Ctrl+E 跳到行尾、Ctrl+U 清掉整行；与 cd 同批发送，避免清行后被当成新输入残留。
function sendTermCd(target) {
  state.pendingTermCwd = String(target);
  const quoted = "'" + String(target).replace(/'/g, "'\\''") + "'";
  return sendTermInput("\u0005\u0015cd " + quoted + "\n");
}

// 规整为绝对路径：相对输入基于当前显示的目录，去掉多余的 /、.、..。
function absNormPath(raw, base) {
  let p = String(raw || "").trim().replace(/\\/g, "/");
  if (!p) return "";
  if (p.charAt(0) !== "/") p = (base || "/").replace(/\/+$/, "") + "/" + p;
  const segs = [];
  p.split("/").forEach(function (s) {
    if (!s || s === ".") return;
    if (s === "..") { segs.pop(); return; }
    segs.push(s);
  });
  return "/" + segs.join("/");
}

// 点击“进入”或回车：空输入或与当前目录一致则不动作；否则让终端 cd，
// 由 syncCwd 跟随刷新。无效路径 cd 会失败，cwd 不变，页面自然不切换。
function navigateToPath(raw) {
  const el = $("pathNote");
  const old = el ? (el.dataset.label || "") : "";
  const base = absNormPath(old || state.cwd, "/");
  const target = absNormPath(raw, base);
  if (!target || target === base) {
    if (el) el.value = old;
    return false;
  }
  // 先还原输入框：有效路径会在 cwd 跟随刷新时更新为新的目录，
  // 无效路径则 cd 失败、cwd 不变，输入框保持当前路径（点击无效）。
  if (el) el.value = old;
  sendTermCd(target).catch(function () { state.pendingTermCwd = null; load(target, true); });
  return true;
}

(function initPathInput() {
  const el = $("pathNote");
  const btn = $("pathGo");
  if (!el) return;
  function restore() { el.value = el.dataset.label || ""; }
  function submit() { navigateToPath(el.value); }
  el.addEventListener("keydown", function (ev) {
    if (ev.key === "Enter") {
      ev.preventDefault();
      submit();
      this.blur();
    } else if (ev.key === "Escape") {
      ev.preventDefault();
      restore();
      this.blur();
    }
  });
  el.addEventListener("blur", restore);
  if (btn) {
    // 阻止按钮抢焦点，避免 blur 先把输入还原成旧路径。
    btn.addEventListener("mousedown", function (ev) { ev.preventDefault(); });
    btn.addEventListener("click", submit);
  }
})();

// ---- 3D 工具栏绑定（从 app.js 迁入，依赖 viewer 函数）----
$("btnMolClose").onclick = closeStructureWithConfirm;
$("molProj").onclick = function () { molSetProjection(!MC.ortho); };
// ↑ 下载按钮：将当前结构文件下载到电脑；保存图片到电脑是左侧独立按钮。
$("molSave").onclick = function () {
  const p = MC.sourcePath || state.viewing || "";
  if (p) downloadFile(p);
  else toast(tx("尚未打开结构"), true, this);
};
$("molSaveImage").onclick = openMolSave;
$("molArchive").onclick = function () { molSaveArchive(this); };
var _saveAsBtn = $("molSaveAsBtn");
if (_saveAsBtn) _saveAsBtn.onclick = function () {
  if (!MC.viewer) { toast(tx("尚未打开结构"), true, this); return; }
  molOpenSaveAsDialog({
    title: tx("另存为"),
    fixedFlags: molCollectFixedFlags(),
    sourcePath: MC.sourcePath || state.viewing || MC.baseName,
  });
};
$("molSaveOk").onclick = confirmMolSave;
$("molSaveCancel").onclick = closeMolSave;
$("molFormat").onchange = syncMolSaveName;
$("molScale").onchange = syncMolSaveName;
$("molSaveName").onkeydown = function (ev) {
  if (ev.key === "Enter") { ev.preventDefault(); confirmMolSave(); }
  else if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); closeMolSave(); }
};
$("molZoomIn").onclick = function () { molZoom(true); };
$("molZoomOut").onclick = function () { molZoom(false); };
$("molSelectAtoms").onclick = function (ev) {
  ev.stopPropagation();
  molCancelPendingAdd();
  MC.selectMode = !MC.selectMode;
  if (MC.selectMode) {
    MC.measureMode = false;
    molSyncMeasureButton();
    molClearMeasure(true);
    MC.selectedAtoms = [];
    molClearSelectionShapes();
  } else {
    MC.selectedAtoms = [];
    molClearSelectionShapes();  // 同时恢复选中前原子样式
    molApplyHiddenAtoms();      // 恢复样式后重新隐藏已删除/已移动的原子
    if (MC.viewer) MC.viewer.render();
  }
  molHideAddPanel();
  molSyncSelectButton();
};
$("molAddAtom").onclick = function (ev) { ev.stopPropagation(); molOpenAddPanel(ev); };
$("molUndoEdit").onclick = function (ev) { ev.stopPropagation(); molCloseHistoryPopup(); molUndoAtomEdit(); };
$("molRedoEdit").onclick = function (ev) { ev.stopPropagation(); molCloseHistoryPopup(); molRedoAtomEdit(); };
const _uDrop = $("molUndoEditDrop");
if (_uDrop) _uDrop.onclick = function (ev) {
  ev.stopPropagation();
  molShowHistoryPopup("undo", "molUndoSplit");
};
const _rDrop = $("molRedoEditDrop");
if (_rDrop) _rDrop.onclick = function (ev) {
  ev.stopPropagation();
  molShowHistoryPopup("redo", "molRedoSplit");
};
(function () {
  const tableBtn = $("molAddTableBtn");
  if (tableBtn) tableBtn.onclick = function (ev) {
    ev.stopPropagation();
    const panel = $("molPeriodicPanel");
    if (panel && !panel.classList.contains("hidden")) molHidePeriodicPanel();
    else molOpenPeriodicPanel(ev);
  };
  const periodic = $("molPeriodicPanel");
  if (periodic) periodic.onclick = function (ev) { ev.stopPropagation(); };
  const confirm = $("molAddConfirm");
  if (confirm) confirm.onclick = function (ev) { ev.stopPropagation(); molSubmitAddAtom(); };
  const bonded = $("molAddBonded");
  if (bonded) {
    bonded.title = tx("添加键和原子（按价键规则）");
    bonded.setAttribute("aria-label", bonded.title);
    bonded.onclick = function (ev) {
      ev.stopPropagation();
      const sym = $("molAddElem") ? molResolveElement($("molAddElem").value) : null;
      if (!sym) { toast(tx("元素名或符号无效"), true, bonded); return; }
      const sels = molAtomPanelSelections();
      if (sels.length) { molCancelPendingAdd(); molAddBondedElement(); return; }
      molHideAddPanel();
      molSetPendingAdd("bond");
      toast(tx("连续点击原子添加键和原子，Shift+点击或 Esc 结束"), false, bonded);
    };
  }
  const ringBtn = $("molAddRingBtn"), ringMenu = $("molAddRingMenu");
  if (ringBtn) {
    ringBtn.title = tx("添加碳环");
    ringBtn.setAttribute("aria-label", ringBtn.title);
  }
  if (ringMenu) ringMenu.querySelectorAll("li span").forEach(function (span) { span.textContent = tx(span.textContent); });
  if (ringBtn && ringMenu) {
    bindDDElements(ringBtn, ringMenu, null, function (val) {
      const size = Number(val), sels = molAtomPanelSelections();
      if (sels.length) { molCancelPendingAdd(); molAddCarbonRing(size, { anchorIndex: sels[0].index }); return; }
      molHideAddPanel();
      molSetPendingAdd("ring", size);
      toast(tx("请点击原子或空白区域以添加碳环"), false, ringBtn);
    });
  }
  const input = $("molAddElem");
  if (input) input.onkeydown = function (ev) {
    if (ev.key === "Enter") { ev.preventDefault(); molSubmitAddAtom(); }
    else if (ev.key === "Escape") { ev.preventDefault(); ev.stopPropagation(); molHideAddPanel(); }
  };
})();
document.addEventListener("keydown", function (ev) {
  if (!MC) return;
  const tag = ev.target && ev.target.tagName;
  if (ev.key === "Escape" && molCancelPendingAdd()) {
    ev.preventDefault(); ev.stopPropagation(); return;
  }
  if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
  if (ev.key === "Delete" || ev.key === "Backspace") {
    if ((MC.pickBonds || []).length) { ev.preventDefault(); molHideSelectedBonds(); return; }
    if (!(MC.selectedAtoms || []).length) return;
    ev.preventDefault(); molDeleteSelected(); return;
  }
  // Ctrl+Shift+F / Cmd+Shift+F：切换选中原子的 x/y/z 固定状态（全固定 ↔ 取消固定）。
  if ((ev.ctrlKey || ev.metaKey) && ev.shiftKey && !ev.altKey &&
      (ev.key === "f" || ev.key === "F")) {
    const reason = molAtomEditBlockReason(false);
    if (reason) { toast(reason, true); return; }
    if (!(MC.selectedAtoms || []).length) return;
    ev.preventDefault(); ev.stopPropagation();
    molToggleSelectedFixed(); return;
  }
  const arrows = { ArrowLeft: 1, ArrowRight: 1, ArrowUp: 1, ArrowDown: 1 };
  if (!arrows[ev.key]) return;
  ev.preventDefault();
  const host = $("molCanvas");
  const cw = (host && host.clientWidth) || window.innerWidth || 800;
  const ch = (host && host.clientHeight) || window.innerHeight || 600;
  const sx = Math.max(12, Math.round(cw * 0.04));
  const sy = Math.max(12, Math.round(ch * 0.04));
  let dx = 0, dy = 0;
  if (ev.key === "ArrowLeft") dx = -sx;
  else if (ev.key === "ArrowRight") dx = sx;
  else if (ev.key === "ArrowUp") dy = -sy;
  else dy = sy;
  const isX = ev.key === "ArrowUp" || ev.key === "ArrowDown";
  const sign = ev.key === "ArrowUp" || ev.key === "ArrowLeft" ? 1 : -1;

  if (ev.shiftKey) {
    // Shift 系列只作用于选中的原子；没有选中原子时忽略。
    if (!(MC.selectedAtoms || []).length) return;
    if (ev.altKey) {
      // Shift+Alt+方向键：选中原子在屏幕内移动（步长与视角平移一致）。
      molMoveSelectedByPixels(dx, dy);
    } else {
      // Shift+方向键：选中原子绕屏幕坐标轴旋转，上/下绕 x 轴、左/右绕 y 轴。
      const rad = getMolAngle() * Math.PI / 180;
      if (isX) molRotateSelectedScreenX(sign * rad);
      else molRotateSelectedScreenY(sign * rad);
    }
    return;
  }

  if (ev.altKey) {
    // Alt+方向键：平移视角，与按住鼠标中键拖动一致，只移动相机。
    if (MC.viewer && typeof MC.viewer.translateScene === "function") {
      MC.viewer.translateScene(dx, dy);
      MC.viewer.render();
      molDrawAxisGizmo();
      molRevealZoomCtl();
      molMarkViewDirty();
    }
    return;
  }

  // 方向键：旋转视角，上/下绕 x 轴、左/右绕 y 轴，角度取工具栏设定值。
  molRotateViewScreen(isX ? "x" : "y", sign);
});
molSyncSelectButton();
molBuildPeriodicTable();
molSyncAtomEditButtons();
$("molRotL").onclick = function (ev) { ev.stopPropagation(); molRotate(1); };
$("molRotR").onclick = function (ev) { ev.stopPropagation(); molRotate(-1); };
function molSyncPanButton() {
  const btn = $("molPanToggle");
  if (!btn) return;
  MC.leftPan = !!MC.leftPan;
  btn.classList.toggle("active", MC.leftPan);
  btn.setAttribute("aria-pressed", MC.leftPan ? "true" : "false");
  const label = MC.leftPan ? "左键平移（已开启）" : "左键平移";
  btn.title = tx(label);
  btn.setAttribute("aria-label", btn.title);
}
$("molPanToggle").onclick = function () {
  MC.leftPan = !MC.leftPan;
  molSyncPanButton();
};
molEnsureZoomCtl();
molSyncZoomCtl();
molSyncPanButton();
$("molMeasureToggle").onclick = function () {
  MC.measureMode = !MC.measureMode;
  molSyncMeasureButton();
  // 关闭只阻止新的左键测量拾取；已有元素标签/距离/角度保留，仍可点“清除选中”清除。
  molMarkViewDirty();
};
molSyncMeasureButton();
// 等值面设置弹窗字段的实时更新（rAF 节流）
let molDensityUpdateScheduled = false;
function scheduleMolDensityUpdate() {
  if (molDensityUpdateScheduled) return;
  molDensityUpdateScheduled = true;
  requestAnimationFrame(function () {
    molDensityUpdateScheduled = false;
    updateMolIsosurface();
  });
}

$("molReset").onclick = resetMolView;
$("molFit").onclick = molFitToView;
$("molPickClear").onclick = function () { molClearMeasure(); };
$("molPickColor").oninput = molApplyAtomStyle;
molAttachColorEditor($("molPickColor"), molApplyAtomStyle);
$("molPickSize").oninput = function () { molApplyAtomStyle(); };
$("molPickSizeRange").oninput = function () {
  const num = $("molPickSize");
  if (num) num.value = this.value;
  molApplyAtomStyle();
};
$("molPickSizeBtn").onclick = function () { molToggleNumPop("molPickSize", this); };
$("molPickReset").onclick = molResetPickSettings;
molSyncClearButton();
// 点击外部关闭密度类型下拉（等值面/透明度已移入设置弹窗）
document.addEventListener("click", function (ev) {
  if (!ev.target.closest(".mol-dd")) {
    document.querySelectorAll(".mol-dd.open").forEach(function (d) { d.classList.remove("open"); });
  }
});
$("molPlay").onclick = function () {
  if (MC.timer && MC.playDir === 1) { stopMolPlay(); return; }
  startMolPlay(1);
};
$("molPlayBack").onclick = function () {
  if (MC.timer && MC.playDir === -1) { stopMolPlay(); return; }
  startMolPlay(-1);
};
$("molFirst").onclick = function () { stopMolPlay(); showMolFrame(0); };
$("molPrev").onclick = function () { stopMolPlay(); showMolFrame(MC.index - 1); };
$("molNext").onclick = function () { stopMolPlay(); showMolFrame(MC.index + 1); };
$("molLast").onclick = function () { stopMolPlay(); showMolFrame(MC.frames - 1); };
$("molRange").oninput = function () { stopMolPlay(); showMolFrame(Number(this.value)); };

// 窗口尺寸变化后画布与投影都会变，下一帧按最新矩阵统一重画覆盖层。
window.addEventListener("resize", function () {
  requestAnimationFrame(function () {
    molSyncViewOverlays();
  });
});
