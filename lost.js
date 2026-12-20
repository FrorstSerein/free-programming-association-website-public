import { listenForKeys, triple } from "./secret-input.js";

function play() {
  import("./snake.js").then(({ playSnake }) => playSnake());
}
triple(document.querySelector(".zero"), play);
listenForKeys({ snake: play });
if (location.hash === "#0x194") {
  history.replaceState(history.state, "", location.pathname + location.search);
  play();
}
