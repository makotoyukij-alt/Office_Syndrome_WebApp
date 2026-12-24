// สลับเปิด/ปิด Sidebar บนมือถือ
document.getElementById("menuBtn")?.addEventListener("click", () => {
  document.getElementById("sidebar").classList.toggle("open");
});

const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content;
const nativeFetch = window.fetch.bind(window);
window.fetch = (input, init = {}) => {
  const method = (
    init.method || (input instanceof Request ? input.method : "GET")
  ).toUpperCase();
  if (!csrfToken || ["GET", "HEAD", "OPTIONS"].includes(method)) {
    return nativeFetch(input, init);
  }
  const headers = new Headers(
    init.headers || (input instanceof Request ? input.headers : undefined),
  );
  headers.set("X-CSRF-Token", csrfToken);
  return nativeFetch(input, { ...init, headers });
};
