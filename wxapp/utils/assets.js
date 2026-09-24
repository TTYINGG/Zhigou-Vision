// Keep the runtime map in JS because older WeChat DevTools builds can fail to
// resolve JSON modules during page bootstrap. asset-map.json remains the
// source of record for tooling and future asset updates.
const DEFAULT_ASSET_MAP = {
  products: {
    "4": "assets/products/product_1004.webp",
    "18": "assets/products/product_1018.webp",
    "19": "assets/products/product_1019.webp",
    "20": "assets/products/product_1020.webp",
  },
  rewards: {
    "1": "assets/rewards/reward_1_thermal_cup.webp",
    "2": "assets/rewards/reward_2_shopping_bag.webp",
    "3": "assets/rewards/reward_3_notebook.webp",
  },
  placeholders: {
    product: "assets/placeholders/product-placeholder.webp",
    reward: "assets/placeholders/reward-placeholder.webp",
  },
};

for (let id = 1001; id <= 1031; id += 1) {
  DEFAULT_ASSET_MAP.products[String(id)] = `assets/products/product_${id}.webp`;
}
for (let id = 1; id <= 32; id += 1) {
  DEFAULT_ASSET_MAP.products[String(id)] = `assets/products/product_${id}.webp`;
}

const assetMap = DEFAULT_ASSET_MAP;
const api = require("./api");

function pathFor(group, id, fallback) {
  const table = assetMap[group] || {};
  const path = table[String(id)];
  return path ? `../../${path}` : `../../${assetMap.placeholders[fallback]}`;
}

function productImage(product) {
  const id = product && typeof product === "object" ? (product.product_id || product.id) : product;
  const imageUrl = product && typeof product === "object" ? product.image_url : "";
  if (imageUrl && /^https?:\/\//i.test(imageUrl)) return imageUrl;
  if (imageUrl && imageUrl.startsWith("/") && api.getBaseUrl()) return api.buildUrl(imageUrl);
  return pathFor("products", id, "product");
}

function rewardImage(id) {
  return pathFor("rewards", id, "reward");
}

function withProductImage(item) {
  return item ? { ...item, image_url: productImage(item) } : item;
}

function withRewardImage(item) {
  return item ? { ...item, image_url: rewardImage(item.gift_id || item.id) } : item;
}

module.exports = { productImage, rewardImage, withProductImage, withRewardImage };
