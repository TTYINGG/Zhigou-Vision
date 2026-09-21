const form = document.getElementById("guide-form");
const purpose = document.getElementById("purpose");
const generate = document.getElementById("generate");
const results = document.getElementById("results");
const list = document.getElementById("items");
function textNode(tag, text, className) {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}
document.querySelectorAll("[data-purpose]").forEach(button => button.addEventListener("click", () => {
  purpose.value = button.dataset.purpose;
  purpose.focus();
}));
function updateProgress() {
  const checked = list.querySelectorAll("input:checked").length;
  document.getElementById("progress").textContent = `已找到 ${checked} / ${list.children.length} 种商品`;
}
form.addEventListener("submit", async event => {
  event.preventDefault();
  if (generate.disabled) return;
  generate.disabled = true;
  generate.textContent = "正在整理采购清单…";
  document.getElementById("guide-error").textContent = "";
  results.hidden = true;
  try {
    const response = await fetch("/api/shopping/plan", {
      method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({purpose: purpose.value}), signal: AbortSignal.timeout(25000),
    });
    const plan = await response.json();
    if (!response.ok) throw new Error(plan.error || "暂时无法生成，请稍后重试");
    document.getElementById("source").textContent = plan.source === "deepseek" ? "智能分析 · 本店在售商品" : "场景与关键词匹配 · 本店在售商品";
    if(plan.rag?.enabled){document.getElementById("source").textContent=`知识增强 · ${plan.rag.generator}`;}
    const evidence=document.getElementById("knowledge-evidence");evidence.replaceChildren();
    if(plan.rag?.enabled){const details=document.createElement("details");details.append(textNode("summary",`查看知识来源（${plan.rag.matched_chunks}个片段）`));plan.rag.evidence.forEach(hit=>details.append(textNode("h3",`${hit.title} · ${hit.id}`),textNode("p",hit.text),textNode("small",hit.source)));if(!plan.rag.matched_chunks)details.append(textNode("p","没有命中相关知识，按本店商品资料匹配。"));evidence.append(details);}
    document.getElementById("total").textContent = plan.total_display;
    document.getElementById("message").textContent = plan.message;
    document.getElementById("note").textContent = plan.note;
    list.replaceChildren();
    plan.items.forEach(item => {
      const card = document.createElement("article");
      card.className = "product-card";
      const top = document.createElement("div"); top.className = "product-top";
      top.append(textNode("h3", item.name), textNode("strong", item.price_display, "price"));
      card.append(top, textNode("p", `${item.unit || "销售单位待补充"} · 库存 ${item.stock_quantity}`, "muted"), textNode("p", item.reason, "reason"), textNode("p", item.location_display, "location"));
      const mapLink = textNode("a", "在立体地图上查看 →", "checkout-link");
      mapLink.href = `/map?product_id=${encodeURIComponent(item.id)}`;
      card.append(mapLink);
      const label = document.createElement("label"); label.className = "found";
      const check = document.createElement("input"); check.type = "checkbox";
      check.addEventListener("change", () => {card.classList.toggle("is-found", check.checked); updateProgress();});
      label.append(check, document.createTextNode("我已找到")); card.append(label); list.append(card);
    });
    updateProgress(); results.hidden = false;
  } catch (error) {
    document.getElementById("guide-error").textContent = error.name === "TimeoutError" ? "分析超时，请稍后重试" : error.message || "网络连接失败，请重试";
  } finally {
    generate.disabled = false; generate.textContent = "生成采购清单 →";
  }
});
