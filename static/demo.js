const message = document.getElementById('demo-message');
const plans = document.getElementById('demo-plan');
function textNode(tag, text) { const node = document.createElement(tag); node.textContent = text; return node; }
async function getData(url, options = {}) {
  const response = await fetch(url, {...options, signal: AbortSignal.timeout(60000)});
  const data = await response.json();
  if (!response.ok) throw new Error(response.status === 401 ? '请先登录，再检查当前账号的演示结果。' : data.error || '请求失败，请重试');
  return data;
}
document.querySelectorAll('[data-purpose]').forEach(button => {
  button.onclick = async () => {
    const buttons = document.querySelectorAll('[data-purpose]');
    buttons.forEach(item => item.disabled = true);
    message.textContent = '正在生成采购清单…'; plans.replaceChildren();
    try {
      const plan = await getData('/api/shopping/plan', {method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify({purpose:button.dataset.purpose})});
      message.textContent = `${plan.items.length} 种备选商品 · ${plan.total_display} · ${plan.rag.generator}`;
      plan.items.forEach(item => {
        const link = textNode('a', `${item.name} · ${item.price_display} · ${item.location_display} →`);
        link.href = `/map?product_id=${item.id}`; link.className = 'plan-line';
        plans.append(link, textNode('p', item.reason));
      });
      if (!plan.items.length) plans.append(textNode('p', plan.message));
      plan.rag.evidence.forEach(hit => {
        const detail = document.createElement('details');
        detail.append(textNode('summary', `${hit.title} · ${hit.source}`), textNode('p', hit.text)); plans.append(detail);
      });
    } catch (error) { message.textContent = error.message; }
    finally { buttons.forEach(item => item.disabled = false); }
  };
});
document.getElementById('check-result').onclick = async function () {
  this.disabled = true;
  const status = document.getElementById('result-status'); status.textContent = '正在核对当前账号订单…';
  try {
    const data = await getData('/api/orders');
    const orders = data.orders || [];
    const paid = orders.find(order => order.payment_status === 'paid' && order.order_status !== 'cancelled');
    status.textContent = paid ? `最近订单中有已支付记录：${paid.order_number}，金额 ${paid.total_display}。如需验收本轮演示，请与刚刚生成的订单号核对。` : orders.length ? '已有订单，请到购物车订单记录中完成待支付订单。' : '当前账号暂无订单，请先完成购物与模拟支付。';
  } catch (error) { status.textContent = error.message; }
  finally { this.disabled = false; }
};
