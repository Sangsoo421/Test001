// 버튼을 누르면 서버의 답을 기다리지 않고 바로 대기 표시(aria-busy)를 붙이고, 화면 갱신이 끝나면 뗀다.
// 모양은 ui/style.py에 있다. 모든 Streamlit 버튼에 적용된다.
(() => {
  const BUTTONS = "[data-testid=stButton] button, [data-testid=stFormSubmitButton] button";
  let finish = null;  // 지금 붙어 있는 표시를 떼는 함수

  const start = (button) => {
    const app = document.querySelector("[data-testid=stApp]");
    let timer;
    const stop = () => {
      observer.disconnect();
      clearTimeout(timer);
      clearTimeout(limit);
      button.removeAttribute("aria-busy");
      finish = null;
    };
    const observer = new MutationObserver(() => {
      clearTimeout(timer);
      // 저장 뒤에는 화면을 한 번 더 그리므로, 잠깐 멈춘 것은 끝으로 보지 않는다.
      if (app.dataset.testScriptState === "notRunning") timer = setTimeout(stop, 150);
    });
    observer.observe(app, { attributes: true, attributeFilter: ["data-test-script-state"] });
    const limit = setTimeout(stop, 30000);  // 연결이 끊긴 경우
    // 답이 아주 빨리 오면 "실행 중"이 화면에 나타나지 않고 끝난다. 그래도 표시가 남지 않게 한다.
    timer = setTimeout(stop, 2000);
    button.setAttribute("aria-busy", "true");
    finish = stop;
  };

  document.addEventListener("click", (event) => {
    const button = event.target.closest?.(BUTTONS);
    if (!button) return;
    if (button.getAttribute("aria-busy") === "true") {  // 처리 중인 버튼을 또 누르면 무시한다.
      event.preventDefault();
      event.stopImmediatePropagation();
      return;
    }
    finish?.();
    start(button);
  }, true);
})();
