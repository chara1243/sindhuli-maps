const $ = id => document.getElementById(id);
const clamp = x => Math.max(0, Math.min(1, x));
const units = { slope: "°", rain: " mm", dist: " m" };

function update() {
  for (const k in units) $(k).previousElementSibling.textContent = $(k).value + units[k];
  const score = 0.5 * clamp($("slope").value / 45)
    + 0.2 * clamp(($("rain").value - 1000) / 1500)
    + 0.2 * Number($("cover").value)
    + 0.1 * clamp(1 - $("dist").value / 500);
  const i = [0.35, 0.5, 0.65].filter(b => score > b).length;
  $("result").textContent = `Score ${score.toFixed(2)}: ${["Low", "Moderate", "High", "Very high"][i]}`;
  $("result").style.background = ["#2c9c5a", "#f2e34c", "#f28c28", "#e8575c"][i];
}
["slope", "rain", "dist", "cover"].forEach(id => $(id).addEventListener("input", update));
update();

document.querySelectorAll("pre").forEach(pre => {
  const text = pre.textContent, b = document.createElement("button");
  b.textContent = "Copy";
  b.onclick = () => navigator.clipboard.writeText(text).then(() => b.textContent = "Copied");
  pre.append(b);
});

// Shows docs/img/map1.png, map2.png ... until one is missing
(function load(n) {
  const img = new Image();
  img.alt = "Example map " + n;
  img.onload = () => { $("gallery").append(img); load(n + 1); };
  img.src = `img/map${n}.png`;
})(1);
