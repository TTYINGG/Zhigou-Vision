export const productImage = (product) => {
  const id = typeof product === "object" ? product.id : product;
  return typeof product === "object" && product.image_url
    ? product.image_url
    : `/images/products/product_${id}.webp`;
};

const rewards = {
  1: "reward_1_thermal_cup.webp",
  2: "reward_2_shopping_bag.webp",
  3: "reward_3_notebook.webp",
};

export const rewardImage = (id) =>
  rewards[id]
    ? `/images/rewards/${rewards[id]}`
    : "/images/product-placeholder.webp";

export const fallbackImage = "/images/product-placeholder.webp";
