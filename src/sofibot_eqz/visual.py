"""The portal's look shared by every page (palette, brand) and the animation of the first screens: particles
that gather into charts. The charts are decorative: their numbers are made up here, never read from data.

Every page has the figure of what is done there (data-viz, FIGURES in the script). On the first start, the welcome
page shows the one of each way to sign in, in turn or the one under the pointer; its form keeps only its own."""

# Light and sober: Datasofi navy for text and main actions, orange as the accent, cyan for links and icons.
PALETTE = """:root{color-scheme:light;--blue:#2C3968;--orange:#D16B1B;--cyan:#279CDB;--teal:#5DAEAB;
--bg:#f5f7fa;--surface:#fff;--surface2:#f0f3f8;--line:#e0e5ee;--line2:#c5cedc;--text:#26314d;--soft:#5c6880;--title:#1d2748;
--link:#1670a6;--tint:#e8f3fa;--good:#1d7658;--danger:#b3261e;--warm:#a04c0e;--shadow:0 1px 2px rgba(29,39,72,.05)}
*{box-sizing:border-box}"""

# Illustrations of the large cards: a chart drawn in white over the card's colour.
CHARTS = {
    "bars": '<svg viewBox="0 0 320 150" aria-hidden="true"><g fill="#fff">' + "".join(
        f'<rect x="{8 + 39 * i}" y="{150 - h}" width="26" height="{h}" rx="2" opacity="{o}"/>'
        for i, (h, o) in enumerate(((46, .28), (66, .34), (58, .34), (84, .42), (76, .42), (102, .55), (94, .55)))
    ) + '</g><rect x="281" y="18" width="26" height="132" rx="2" fill="#f0a261"/></svg>',
    "line": '<svg viewBox="0 0 320 150" aria-hidden="true"><path d="M0 122C40 112 58 78 96 84s54 30 92 4 62-62 132-70v132H0z" fill="#fff" opacity=".16"/>'
            '<path d="M0 122C40 112 58 78 96 84s54 30 92 4 62-62 132-70" fill="none" stroke="#fff" stroke-width="4"/>'
            '<circle cx="188" cy="88" r="8" fill="#f0a261"/><path d="M188 100v50" stroke="#fff" stroke-dasharray="3 5" opacity=".6"/></svg>',
    "dots": '<svg viewBox="0 0 320 150" aria-hidden="true"><g fill="#fff">' + "".join(
        f'<circle cx="{14 + 21 * i}" cy="{132 - 7.4 * i + ((i * 37 + j * 53) % 44) - 22}" r="{3 + (i * j) % 4}" opacity="{.3 + .12 * j}"/>'
        for i in range(15) for j in range(4)) + '</g><path d="M6 140 314 22" stroke="#f0a261" stroke-width="3"/></svg>',
}
BRAND = ("url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'%3E"
         "%3Crect x='2' y='12' width='5' height='10' rx='1' fill='%235DAEAB'/%3E"
         "%3Crect x='9.5' y='7' width='5' height='15' rx='1' fill='%23279CDB'/%3E"
         "%3Crect x='17' y='2' width='5' height='20' rx='1' fill='%23D16B1B'/%3E%3C/svg%3E\")")

SCRIPT = """<script>
document.addEventListener("DOMContentLoaded", function () {
  var canvas = document.querySelector("canvas.viz"), ctx = canvas.getContext("2d");
  var still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  var NAVY = [44, 57, 104], CYAN = [39, 156, 219], TEAL = [93, 174, 171], ORANGE = [209, 107, 27], PALE = [170, 196, 222];
  var band = canvas.closest(".pagehead"), N = band ? 1000 : innerWidth < 700 ? 800 : 1500, grain = 0, HOLD = 5200, W = 0, H = 0, box = {}, parts = [], shape = 0, since = 0, pointer = null, axes = 0, last = 0;

  function bars() {  // a column chart, each column a lattice of points
    var heights = [.30, .42, .37, .55, .50, .66, .61, .80, .95], cols = 7, out = [];
    var total = heights.reduce(function (a, b) { return a + b; }, 0);
    heights.forEach(function (h, b) {
      var count = Math.round(N * h / total), rows = Math.ceil(count / cols);
      for (var k = 0; k < count; k++) out.push([(b + .16 + .68 * (k % cols) / (cols - 1)) / heights.length,
        h * (Math.floor(k / cols) + .5) / rows, b === heights.length - 1 ? ORANGE : b % 2 ? CYAN : NAVY]);
    });
    return out;
  }
  function trend(x) { return .24 + .52 * x + .10 * Math.sin(x * 9) + .04 * Math.sin(x * 21); }
  function lines() {  // two series, the first one with its area
    var out = [];
    for (var i = 0; i < N; i++) {
      var x = Math.random(), kind = i % 20;
      if (kind < 8) out.push([i / N, trend(i / N), CYAN]);
      else if (kind < 13) out.push([i / N, .16 + .26 * i / N + .05 * Math.sin(i / N * 12 + 2), ORANGE]);
      else out.push([x, trend(x) * Math.pow(Math.random(), .7) * .96, PALE]);
    }
    return out;
  }
  function donut() {  // four parts of a whole
    var sizes = [.42, .27, .19, .12], colors = [NAVY, CYAN, TEAL, ORANGE], out = [], start = 0, rings = 9;
    sizes.forEach(function (size, s) {
      var count = Math.round(N * size);
      for (var k = 0; k < count; k++) {
        var r = .29 + .19 * (k % rings) / (rings - 1);
        var angle = 2 * Math.PI * (start + .008 + (size - .016) * Math.floor(k / rings) / Math.ceil(count / rings));
        out.push([r * Math.sin(angle), r * Math.cos(angle), colors[s], 1]);
      }
      start += size;
    });
    return out;
  }
  function scatter() {  // a correlation
    var out = [], colors = [CYAN, NAVY, TEAL, ORANGE];
    for (var i = 0; i < N; i++) {
      var x = Math.random(), spread = (Math.random() + Math.random() + Math.random() - 1.5) * .34;
      out.push([x, .24 + .52 * x + spread * (.30 / .34), colors[i % 7 < 3 ? 0 : i % 7 < 5 ? 1 : i % 7 < 6 ? 2 : 3]]);
    }
    return out;
  }
  // A drawing on a sheet 200 high (200 wide unless told), as a lattice of points. streams: lines of points
  // that travel from one place to another, [x0, x1, y, colour].
  function figure(paint, width, streams) {
    width = width || 200;
    var sheet = document.createElement("canvas"), pen = sheet.getContext("2d", {willReadFrequently: true}), out = [], area = 0;
    sheet.width = width; sheet.height = 200; paint(pen);
    var data = pen.getImageData(0, 0, width, 200).data, moving = streams ? 14 * streams.length : 0;
    for (var i = 3; i < data.length; i += 4) if (data[i] > 200) area++;
    var step = Math.sqrt(area / (N - moving));
    for (var y = step / 2; y < 200; y += step) for (var x = step / 2; x < width; x += step) {
      var at = 4 * ((y | 0) * width + (x | 0));
      if (data[at + 3] > 200) out.push([(x - width / 2) / 200, .5 - y / 200, [data[at], data[at + 1], data[at + 2]], width / 200]);
    }
    (streams || []).forEach(function (s) {
      for (var k = 0; k < 14; k++) out.unshift([0, .5 - s[2] / 200, s[3], width / 200,
        {from: (s[0] - width / 2) / 200, to: (s[1] - width / 2) / 200, phase: k / 14}]);
    });
    out.grain = step / 200;
    return out;
  }
  function css(color) { return "rgb(" + color.join() + ")"; }
  function padlock() {
    return figure(function (pen) {
      pen.strokeStyle = css(NAVY); pen.lineWidth = 15;
      pen.beginPath(); pen.moveTo(64, 92); pen.lineTo(64, 58); pen.arc(100, 58, 36, Math.PI, 0); pen.lineTo(136, 92); pen.stroke();
      pen.fillStyle = css(CYAN); pen.beginPath(); pen.roundRect(38, 92, 124, 94, 10); pen.fill();
      pen.clearRect(84, 112, 32, 56);
      pen.fillStyle = css(ORANGE); pen.beginPath(); pen.arc(100, 128, 11, 0, 7); pen.fill(); pen.fillRect(95, 132, 10, 30);
    });
  }
  function phone() {  // with a chart and the six digits of the code
    return figure(function (pen) {
      pen.strokeStyle = css(NAVY); pen.lineWidth = 8; pen.beginPath(); pen.roundRect(48, 6, 104, 188, 16); pen.stroke();
      [34, 52, 46, 78].forEach(function (h, i) {
        pen.fillStyle = css(i === 3 ? ORANGE : i % 2 ? TEAL : CYAN); pen.fillRect(64 + 19 * i, 130 - h, 14, h);
      });
      pen.fillStyle = css(NAVY);
      for (var d = 0; d < 6; d++) { pen.beginPath(); pen.arc(66 + 13 * d + (d > 2 ? 4 : 0), 158, 4.6, 0, 7); pen.fill(); }
    });
  }
  function squares() {
    return figure(function (pen) {
      [["#f25022", 16, 16], ["#7fba00", 104, 16], ["#00a4ef", 16, 104], ["#ffb900", 104, 104]].forEach(function (s) {
        pen.fillStyle = s[0]; pen.fillRect(s[1], s[2], 80, 80);
      });
    });
  }
  function block(pen, color, x, y, w, h, r) { pen.fillStyle = css(color); pen.beginPath(); pen.roundRect(x, y, w, h, r || 0); pen.fill(); }
  function disc(pen, color, x, y, r) { pen.fillStyle = css(color); pen.beginPath(); pen.arc(x, y, r, 0, 7); pen.fill(); }
  function cut(pen, paint) { pen.save(); pen.globalCompositeOperation = "destination-out"; paint(); pen.restore(); }
  function columns(pen, x, base, scale, colors) {
    [.42, .62, .54, .78, 1].forEach(function (h, i) { block(pen, colors[i], x + 21 * scale * i, base - 110 * scale * h, 15 * scale, 110 * scale * h, 1); });
  }
  var LIVE = [CYAN, TEAL, CYAN, NAVY, ORANGE], IDLE = [PALE, PALE, PALE, PALE, PALE];
  function database(on) {  // the database and, once it is configured, its data on the way to a chart
    return function () {
      return figure(function (pen) {
        block(pen, NAVY, 10, 40, 112, 124);
        pen.beginPath(); pen.ellipse(66, 164, 56, 18, 0, 0, 7); pen.fill();
        pen.fillStyle = css(CYAN); pen.beginPath(); pen.ellipse(66, 38, 56, 18, 0, 0, 7); pen.fill();
        cut(pen, function () {
          pen.lineWidth = 7; pen.beginPath(); pen.ellipse(66, 42, 60, 22, 0, 0, Math.PI); pen.stroke();
          pen.font = "bold 46px Arial"; pen.textAlign = "center"; pen.fillText("SQL", 66, 134);
        });
        columns(pen, 246, 166, 1.1, on ? LIVE : IDLE); block(pen, on ? NAVY : PALE, 240, 172, 120, 6);
      }, 370, on ? [[132, 236, 84, CYAN], [132, 236, 108, TEAL], [132, 236, 132, ORANGE]] : null);
    };
  }
  function grid(granted) {  // a table; granted: the cells a role may see
    return function () {
      return figure(function (pen) {
        for (var c = 0; c < 5; c++) for (var r = 0; r < 5; r++) {
          var color = !r || !c ? NAVY : !granted ? (c === 4 ? ORANGE : CYAN) : "1101100111100010"[4 * (r - 1) + c - 1] === "1" ? TEAL : PALE;
          block(pen, color, 10 + 52 * c, 14 + 36 * r, 46, 29, 3);
        }
      }, 280);
    };
  }
  function person(pen, color, x, y, k) {
    disc(pen, color, x, y, 22 * k);
    pen.beginPath(); pen.ellipse(x, y + 78 * k, 40 * k, 48 * k, 0, Math.PI, 0); pen.fill();
  }
  function people() {
    return figure(function (pen) {
      person(pen, CYAN, 56, 66, 1); person(pen, TEAL, 244, 66, 1);
      cut(pen, function () { person(pen, NAVY, 150, 50, 1.65); });
      person(pen, NAVY, 150, 52, 1.45);
    }, 300);
  }
  function card() {  // a local account: who, and their key
    return figure(function (pen) {
      pen.strokeStyle = css(NAVY); pen.lineWidth = 8; pen.beginPath(); pen.roundRect(8, 22, 264, 156, 14); pen.stroke();
      person(pen, CYAN, 76, 74, .9);
      block(pen, PALE, 140, 56, 104, 12, 3); block(pen, PALE, 140, 80, 74, 12, 3);
      pen.strokeStyle = css(ORANGE); pen.lineWidth = 10; pen.beginPath(); pen.arc(158, 130, 14, 0, 7); pen.stroke();
      block(pen, ORANGE, 174, 125, 70, 10); block(pen, ORANGE, 216, 132, 9, 15); block(pen, ORANGE, 234, 132, 9, 18);
    }, 280);
  }
  function sheet(pen, x, colors) {  // a report
    pen.strokeStyle = css(NAVY); pen.lineWidth = 7; pen.beginPath(); pen.roundRect(x, 12, 132, 176, 8); pen.stroke();
    block(pen, NAVY, x + 18, 34, 64, 10, 2); block(pen, PALE, x + 18, 54, 96, 8, 2);
    columns(pen, x + 17, 168, .84, colors);
  }
  function talk() {  // what you ask your AI becomes a report
    return figure(function (pen) {
      block(pen, CYAN, 8, 42, 136, 92, 18);
      pen.beginPath(); pen.moveTo(34, 126); pen.lineTo(34, 166); pen.lineTo(76, 130); pen.fill();
      cut(pen, function () { [46, 76, 106].forEach(function (x) { disc(pen, NAVY, x, 88, 9); }); });
      sheet(pen, 256, LIVE);
    }, 396, [[156, 244, 78, CYAN], [156, 244, 100, ORANGE]]);
  }
  function approved() {
    return figure(function (pen) {
      sheet(pen, 24, LIVE);
      cut(pen, function () { disc(pen, NAVY, 170, 142, 52); });
      disc(pen, TEAL, 170, 142, 44);
      cut(pen, function () { pen.lineWidth = 11; pen.beginPath(); pen.moveTo(149, 143); pen.lineTo(165, 159); pen.lineTo(192, 126); pen.stroke(); });
    }, 230);
  }
  function lens() {
    return figure(function (pen) {
      columns(pen, 56, 138, .78, LIVE);
      pen.strokeStyle = css(NAVY); pen.lineWidth = 13; pen.beginPath(); pen.arc(96, 92, 76, 0, 7); pen.stroke();
      pen.lineWidth = 20; pen.beginPath(); pen.moveTo(154, 148); pen.lineTo(194, 188); pen.stroke();
    }, 206);
  }
  function book() {
    return figure(function (pen) {
      [[CYAN, 1], [NAVY, -1]].forEach(function (half) {
        pen.fillStyle = css(half[0]); pen.beginPath(); pen.moveTo(140 - 5 * half[1], 44); pen.quadraticCurveTo(140 - 60 * half[1], 8, 140 - 130 * half[1], 28);
        pen.lineTo(140 - 130 * half[1], 162); pen.quadraticCurveTo(140 - 60 * half[1], 142, 140 - 5 * half[1], 178); pen.fill();
        cut(pen, function () { [62, 88, 114].forEach(function (y) {
          pen.lineWidth = 8; pen.beginPath(); pen.moveTo(140 - 28 * half[1], y + 4); pen.quadraticCurveTo(140 - 66 * half[1], y - 12, 140 - 108 * half[1], y - 8); pen.stroke();
        }); });
      });
    }, 280);
  }
  var FIGURES = {contrasena: padlock, totp: phone, entra: squares, sql: database(true), "sql-off": database(false), tabla: grid(false),
    permisos: grid(true), usuarios: people, cuentas: card, ia: talk, revision: approved, consultas: lens, docs: book,
    bars: bars, lines: lines, donut: donut, scatter: scatter};
  var choices = [].slice.call(document.querySelectorAll("a.choice[data-viz]")), form = document.querySelector("form[data-viz]"), held = false;
  var names = choices.length ? choices.map(function (c) { return c.dataset.viz; })
    : (form || canvas).dataset.viz ? (form || canvas).dataset.viz.split(" ") : ["bars", "lines", "donut", "scatter"];
  var SHAPES = names.map(function (name) { return FIGURES[name] || bars; });
  function mark() { choices.forEach(function (c, i) { c.classList.toggle("on", i === shape); }); }
  function show(next, push) {
    shape = next; since = 0; mark(); aim();
    parts.forEach(function (p) { p.vx += (Math.random() - .5) * push; p.vy += (Math.random() - .5) * push; });
    if (still) draw(0);
  }

  function place(point) {
    if (point[3]) {
      var side = Math.min(box.h, box.w / point[3]) * 1.04;
      return [box.x + box.w / 2 + point[0] * side, box.y + box.h / 2 - point[1] * side];
    }
    return [box.x + point[0] * box.w, box.y + box.h - point[1] * box.h];
  }
  function aim() {
    var points = SHAPES[shape]();
    grain = points.grain || 0;
    parts.forEach(function (p, i) {
      p.point = points[i % points.length];
      p.delay = Math.random() * 45;
      var at = place(p.point); p.tx = at[0]; p.ty = at[1];
    });
  }
  function size() {
    var ratio = Math.min(devicePixelRatio || 1, 2), rect = canvas.getBoundingClientRect();
    W = rect.width; H = rect.height;
    canvas.width = W * ratio; canvas.height = H * ratio; ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    var w = Math.min(W * .84, 980), h = Math.min(H * (band ? .84 : .8), w * .72);
    box = {x: (W - w) / 2, y: (H - h) / 2, w: w, h: h};
    parts.forEach(function (p) { if (p.point) { var at = place(p.point); p.tx = at[0]; p.ty = at[1]; } });
  }
  function move(p) {
    var way = p.point[4];
    if (way) {
      var t = (last / 2600 + way.phase) % 1;
      p.tx = place([way.from + (way.to - way.from) * t, p.point[1], 0, p.point[3]])[0];
      if (p.t > t) { p.x = p.tx; p.y = p.ty; }  // back to the start of its line
      p.t = t;
    }
    if (p.delay > 0) { p.delay--; p.x += p.vx; p.y += p.vy; p.vx *= .97; p.vy *= .97; return; }
    p.vx = (p.vx + (p.tx - p.x) * .012) * .86; p.vy = (p.vy + (p.ty - p.y) * .012) * .86;
    if (pointer) {
      var dx = p.x - pointer[0], dy = p.y - pointer[1], d = dx * dx + dy * dy;
      if (d < 3600 && d > 0) { p.vx += dx / d * 14; p.vy += dy / d * 14; }
    }
    p.x += p.vx; p.y += p.vy;
    for (var c = 0; c < 3; c++) p.color[c] += (p.point[2][c] - p.color[c]) * .06;
  }
  function draw(time) {
    ctx.clearRect(0, 0, W, H);
    var flat = parts[0].point[3] ? 0 : 1;  // a figure or a donut has no axes
    axes += (flat - axes) * .05;
    if (still) { axes = flat; parts.forEach(function (p) { p.x = p.tx; p.y = p.ty; p.color = p.point[2]; }); }
    ctx.lineWidth = 1;
    for (var g = 0; g <= 4; g++) {
      var y = Math.round(box.y + box.h * g / 4) + .5;
      ctx.strokeStyle = "rgba(44,57,104," + (g === 4 ? .35 : .09) * axes + ")";
      ctx.beginPath(); ctx.moveTo(box.x - 8, y); ctx.lineTo(box.x + box.w + 8, y); ctx.stroke();
    }
    var radius = grain ? Math.max(.8, Math.min(3, grain * .4 * Math.min(box.h, box.w / parts[0].point[3])))
      : Math.max(1.1, Math.min(2.7, box.w / 250));
    parts.forEach(function (p, i) {
      ctx.fillStyle = "rgb(" + (p.color[0] | 0) + "," + (p.color[1] | 0) + "," + (p.color[2] | 0) + ")";
      ctx.beginPath();
      ctx.arc(p.x, p.y + (still ? 0 : Math.sin(time / 900 + i) * .5), radius, 0, 6.2832); ctx.fill();
    });
  }
  function frame(time) {
    if (!since) since = time;
    if (!held && time - since > (SHAPES.length > 1 ? HOLD : 2 * HOLD) && !(band && SHAPES.length < 2)) show((shape + 1) % SHAPES.length, 5);
    // The same speed on a 60 Hz and a 144 Hz screen: one step every 16 ms, whatever the frame rate.
    if (!last || time - last > 250) last = time - 250;
    for (; time - last >= 16; last += 16) parts.forEach(move);
    if (W) draw(time);
    requestAnimationFrame(frame);  // the browser pauses it while the tab is hidden
  }
  size();
  for (var i = 0; i < N; i++) parts.push({x: Math.random() * W, y: Math.random() * H, vx: 0, vy: 0, color: PALE.slice()});
  mark(); aim();
  parts.forEach(function (p) { p.delay *= .4; });  // the first chart, sooner
  new ResizeObserver(function () { size(); if (still) draw(0); }).observe(canvas);
  choices.forEach(function (c, i) {
    function hold() { held = true; if (shape !== i) show(i, 3); }
    function release() { held = false; since = 0; }
    c.addEventListener("pointerenter", hold); c.addEventListener("focus", hold);
    c.addEventListener("pointerleave", release); c.addEventListener("blur", release);
  });
  if (still) { draw(0); return; }
  canvas.addEventListener("pointermove", function (e) { pointer = [e.offsetX, e.offsetY]; });
  canvas.addEventListener("pointerleave", function () { pointer = null; });
  requestAnimationFrame(frame);
});
</script>"""


def canvas(figures: str = "") -> str:
    """figures: one name, or several separated by spaces to show them in turn. None: the charts."""
    return f'<canvas class="viz" data-viz="{figures}" aria-hidden="true"></canvas>'


PARTICLES = canvas() + SCRIPT
