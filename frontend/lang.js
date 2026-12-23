// 中英文切换：选择存在 cookie 里，后端也能读到
const lang = document.cookie.includes("lang=en") ? "en" : "zh";

// 根据现在的语言，二选一
function t(zh, en) {
  return lang === "en" ? en : zh;
}

// 英文时，把有 data-en 的标签换成英文
if (lang === "en") {
  document.documentElement.lang = "en";
  document.querySelectorAll("[data-en]").forEach(el => {
    el.textContent = el.dataset.en;
  });
}

// 切换按钮
const langButton = document.getElementById("lang");
langButton.textContent = t("English", "中文");
langButton.lang = t("en", "zh-CN");
langButton.onclick = () => {
  document.cookie = `lang=${t("en", "zh")}; path=/; max-age=31536000; SameSite=Lax`;
  location.reload();
};
