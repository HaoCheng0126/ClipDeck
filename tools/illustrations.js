// Original animated landscape studies for the three sample reels.
const can = document.createElement("canvas");
can.width = 450;
can.height = 800;
const g = can.getContext("2d"),
  pi = Math.PI,
  S = Math.sin,
  C = Math.cos;
const box = (x, y, w, h, color, r = 0) => {
  g.beginPath();
  g.roundRect(x, y, w, h, r);
  g.fillStyle = color;
  g.fill();
};
const dot = (x, y, r, color, q = r) => {
  g.beginPath();
  g.ellipse(x, y, r, q, 0, 0, 2 * pi);
  g.fillStyle = color;
  g.fill();
};
const line = (d, color, w = 1) => {
  g.lineCap = "round";
  g.strokeStyle = color;
  g.lineWidth = w;
  g.stroke(new Path2D(d));
};
const shape = (d, color) => {
  g.fillStyle = color;
  g.fill(new Path2D(d));
};
const at = (x, y, sc, angle, fn) => {
  g.save();
  g.translate(x, y);
  g.scale(sc, sc);
  g.rotate(angle);
  fn();
  g.restore();
};
const gradient = (a, b, ...colors) => {
  let l = g.createLinearGradient(0, a, 0, b);
  colors.forEach((c, i) => l.addColorStop(i / (colors.length - 1), c));
  return l;
};
function cloud(x, y, s, color = "#fffcee") {
  at(x, y, s, 0, () => {
    dot(16, -2, 32, color, 9);
    dot(43, -10, 24, color, 18);
    dot(75, -2, 30, color, 10);
    box(-18, 0, 126, 8, color, 5);
    box(105, 4, 16, 4, color, 2);
  });
}
let seed = 55;
function rand() {
  seed = (48271 * seed) % 2147483647;
  return seed / 2147483647;
}
function rays(x, y, rx, t, col) {
  for (let i = 0; i < 120; i++) {
    let p = rand(),
      w = (rand() + 0.2) * (8 + p * 46);
    box(
      x + (rand() - 0.5) * rx * (0.54 + p) + 6 * S(p * 30 + t * 6),
      y + p * 340,
      w,
      1 + p * 4,
      col,
      2,
    );
  }
}
function bird(x, y, s, t, color = "#17355d") {
  at(x, y, s, -0.2, () => {
    const a = 9 + 5 * S(6 * t + x * 0.001);
    line("M-19 " + -a + " Q-6 " + -a * 0.7 + " 0 2Q6 -7 19 -7", color, 3);
  });
}
function yacht(x, y, s, t) {
  at(x, y + 3 * S(t * 3), s, 0.035 * S(3 * t), () => {
    shape("M-71 0 L74 0L47 22H-45Z", "#0f3957");
    box(-69, 0, 143, 5, "#fff4dd");
    box(-5, -156, 4, 156, "#173e52");
    shape("M0 -147Q47 -93 62 -10H0Z", "#fffcea");
    shape("M-8 -128L-57 -10H-8Z", "#ffb16a");
    shape("M-8 -64L-34 -64L-43 -43H-8Z", "#fff5dc");
    shape("M-1 -153L-29 -143L-1 -136Z", "#e9613f");
    line("M-79 22H63M-90 33H-24", "#fffefa", 3);
  });
}
function bay(t) {
  box(0, 0, 450, 800, gradient(0, 430, "#318ee6", "#83e0fd", "#fff2c0"));
  dot(332, 222, 72, "#ffefad");
  dot(332, 222, 63, "#fff8d2");
  cloud(12 + 3 * t, 138, 1.25);
  cloud(208 + 2 * t, 102, 0.54);
  cloud(310 + t, 265, 1.4);
  shape(
    "M-20 294L65 254L112 314L163 290L257 394L316 349L351 361L455 283V488H0Z",
    "#6bb9cb",
  );
  shape("M0 333L90 380L144 349L205 404H270L450 345V471H0Z", "#3292a3");
  box(0, 414, 450, 386, gradient(414, 790, "#75e4e4", "#16aec6", "#14649f"));
  rays(291, 414, 120, t, "#fff9d58f");
  rays(127, 414, 560, t, "#e3feff8c");
  shape("M-3 314L65 344L75 367L114 378L142 424L218 450L240 507H0Z", "#156178");
  shape("M0 361L72 376L109 387L235 464L209 466L66 434L0 431Z", "#71ba68");
  shape("M0 379L62 398L108 452L113 508L176 507L185 544L0 586Z", "#0e5063");
  at(104, 418, 0.98, 0, () => {
    shape("M-27 0L-16 -110H16L25 0Z", "#fff7d9");
    shape("M-23 -40L-20 -69H20L22 -40Z", "#fa6539");
    box(-20, -132, 40, 25, "#144960");
    box(-12, -128, 24, 16, "#ffde6a", 2);
    box(-28, -111, 56, 7, "#133b50");
    shape("M-31 -131L0 -155L30 -131Z", "#e9582f");
    box(-5, -24, 11, 24, "#17506b");
  });
  yacht(335 - 5 * t, 485, 0.37, 1 + t);
  yacht(244 + 9 * t, 632, 1.08, t);
  for (let i = 0; i < 3; i++)
    bird(
      142 + i * 42 + 7 * t,
      205 + S(i * 3) * 25 + 8 * i,
      1 - i * 0.16,
      t + i,
    );
  shape("M0 596Q64 659 134 702L244 800H0Z", "#1a4761");
  for (let i = 0; i < 47; i++) {
    let x = rand() * 230;
    dot(
      x,
      619 + 0.78 * x + rand() * 65,
      12 + rand() * 34,
      ["#104d55", "#057977", "#3da568", "#116762"][i % 4],
    );
  }
}
function balloon(x, y, s, t) {
  at(x, y + 6 * S(1.2 * t), s, 0.035 * S(1.3 * t), () => {
    line("M-26 76L-10 117M26 76L10 117", "#57332e", 2);
    box(-13, 111, 26, 21, "#7c3722", 4);
    box(-15, 111, 30, 5, "#331e25", 2);
    shape(
      "M-29 84 C-42 60 -90 24 -90 -17C-90 -121 90 -121 90 -17C90 24 42 60 29 84Z",
      "#eb4a29",
    );
    shape("M-22 84 C-47 27 -104 -77 0 -94C104 -77 47 27 22 84Z", "#fff4cd");
    shape("M-11 84C-28 15 -44 -77 0 -94C44 -77 28 15 11 84Z", "#ff6433");
    shape("M-84 10Q-79 35 -29 84H29Q78 35 84 10Q0 53 -84 10Z", "#9925302a");
    box(-30, 80, 60, 9, "#bd321a", 3);
  });
}
function hills(t) {
  box(0, 0, 450, 800, gradient(0, 540, "#326de1", "#69bafb", "#ffe4a4"));
  dot(128, 296, 80, "#fff6c5");
  cloud(-62 + 5 * t, 132, 1.6);
  cloud(282 + 5 * t, 101, 0.6);
  cloud(276 + 4 * t, 350, 1.38, "#ffefd1");
  for (let i = 0; i < 4; i++)
    bird(
      55 + i * 32 + 8 * t,
      201 + 12 * S(6 * t * 0.06 + i * 3) + 8 * i,
      0.8 - i * 0.12,
      t * 0.9 + i,
    );
  shape("M0 429L75 354L147 430L240 363L327 466L460 353V607H0Z", "#5b92d1");
  shape("M0 465L85 416L161 464L249 420L324 474L476 428V574H0Z", "#386cae");
  shape("M-6 543Q213 429 460 497V800H0Z", "#1c706b");
  shape("M0 493 Q190 499 495 781V810H0Z", "#b1cc52");
  shape("M450 518Q216 498 -11 740V825H465Z", "#6abb7e");
  shape(
    "M294 573C204 599 278 630 309 659S299 732 264 815H155 Q352 711 267 647T294 573Z",
    "#f6df94",
  );
  for (let i = 0; i < 35; i++) {
    const x = rand() * 180,
      y = 507 + rand() * 100 + s(x);
    function s(x) {
      return x * 0.21;
    }
    at(x, y, 0.2 + rand() * 0.32, 0, () => {
      box(-4, -71, 8, 71, "#1b4b3f");
      dot(0, -66, 22, i % 2 ? "#21755e" : "#184d57", 49);
    });
  }
  balloon(87 + t * 2, 382, 0.32, t + 0.5);
  balloon(270 + t * 4, 265, 1.1, t);
  shape("M0 638 Q85 626 185 812H0Z", "#11815c");
  shape("M451 622Q362 634 303 810H470Z", "#156b58");
  for (let i = 0; i < 253; i++) {
    let x = rand() * 450,
      y = 678 + rand() * 151;
    if (x > 147 && x < 327) continue;
    let r = 1 + rand() * 6;
    dot(
      x + 3 * S(t * 2 + i),
      y,
      r,
      ["#ffac30", "#ffede0", "#f17440", "#ffcf41", "#78bb6d"][i % 5],
      r * 0.88,
    );
  }
}
function rail(t) {
  box(
    0,
    0,
    450,
    800,
    gradient(0, 536, "#b7557a", "#ff805d", "#ffb965", "#ffedb3"),
  );
  dot(212, 277, 112, "#fff6b8");
  cloud(251 + 5 * t, 192, 1.6, "#fdd68f");
  cloud(-46 + 4 * t, 261, 1.5, "#ffbc73");
  cloud(87 + t * 3, 134, 0.67, "#ffb36d");
  for (let i = 0; i < 4; i++)
    bird(
      103 + i * 53 + t * 8,
      131 + S(i) * 34,
      0.55 + i * 0.1,
      t + i,
      "#723e57",
    );
  shape("M0 408L71 361L155 416L264 354L326 417L469 360V535H0Z", "#d97957");
  shape("M-10 385L71 403L136 457L253 430L337 455L473 397V577H-7Z", "#ab4e4b");
  box(0, 470, 450, 330, gradient(470, 800, "#ffa366", "#ad5067"));
  rays(173, 457, 340, t, "#ffdf86ba");
  rays(114, 490, 220, t, "#ffe5a1");
  shape("M0 475 L72 509L122 557L177 553L192 614H0Z", "#64385c");
  box(0, 554, 450, 35, "#562844");
  for (let x = 0; x < 520; x += 128) {
    box(x, 582, 20, 257, "#562844");
    shape("M" + x + " 580l56 33 -41 -9z", "#562844");
  }
  at(24 + 58 * t, 551, 1, 0, () => {
    for (let i = 0; i < 4; i++)
      at(-i * 173, 0, 1, 0, () => {
        box(-173, -55, 169, 54, "#ffd389", 7);
        box(-173, -22, 169, 18, "#e4582e", 2);
        for (let k = 0; k < 5; k++) {
          box(-162 + k * 31, -46, 24, 21, "#563250", 3);
          box(-145 + k * 31, -46, 5, 21, "#905064", 2);
        }
        for (let x of [-142, -26]) dot(x, -3, 6, "#361a3e");
      });
  });
  for (let i = 0; i < 2; i++) {
    let x = i * 347 + 48;
    line("M" + x + " 557 v-171m-34 8h64", "#42203d", 5);
  }
  line("M-50 386 Q210 441 500 374M-50 405 Q210 462 500 395", "#562844", 2);
  for (let i = 0; i < 41; i++) {
    let x = rand() * 525;
    dot(
      x,
      685 + rand() * 110,
      18 + rand() * 52,
      ["#532048", "#592344", "#4a2347", "#381f43"][i % 4],
    );
  }
  for (let i = 0; i < 78; i++) {
    let x = rand() * 450;
    line(
      "M" +
        x +
        " 800q-7 -90 " +
        (rand() * 46 + S(t + 1) * 7 - 35) +
        " -" +
        (rand() * 140 + 20),
      "#36213b",
      3,
    );
  }
}
globalThis.draw = (scene, t) => {
  seed = 625;
  g.save();
  [hills, bay, rail][scene](t);
  g.restore();
  return can.toDataURL("image/jpeg", 0.94).split(",")[1];
};
