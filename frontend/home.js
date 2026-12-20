// Legacy previews also use this entry for archive photo previews.
import "./carousel.js";
import "../photo-dialog.js";
import { setupPractice } from "./practice.js";

const learning = document.querySelector(".learning");
if (learning) setupPractice(learning);

const review = document.querySelector("[data-review-check]");
async function checkAdmission(announce) {
  const status = document.querySelector("[data-review-status]");
  review.disabled = true;
  try {
    const response = await fetch("/api/session", { cache: "no-store" });
    if (!response.ok) throw new Error();
    const { user } = await response.json();
    if (!user) return location.replace("/login.html");
    if (!user.pending) return location.replace("/member.html");
    document.querySelector("[data-review-name]").textContent = "「" + user.username + "」";
    if (announce) status.textContent = "管理员尚未确认，请稍后再查看。";
  } catch {
    status.textContent = "暂时无法查询，请稍后重试。";
  } finally {
    review.disabled = false;
  }
}
if (review) {
  checkAdmission(false);
  review.addEventListener("click", () => checkAdmission(true));
}
const logout = document.querySelector("[data-review-logout]");
logout?.addEventListener("click", async () => {
  logout.disabled = true;
  try {
    const response = await fetch("/api/logout", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: "{}",
    });
    if (response.ok || response.status === 401) return location.replace("/login.html");
  } catch { /* Keep the review page available to retry. */ }
  document.querySelector("[data-review-status]").textContent = "退出失败，请检查网络后重试。";
  logout.disabled = false;
});
