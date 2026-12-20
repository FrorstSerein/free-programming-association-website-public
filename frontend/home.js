// Legacy previews also use this entry for archive photo previews.
import "./carousel.js";
import "../photo-dialog.js";
import { setupPractice } from "./practice.js";

const learning = document.querySelector(".learning");
if (learning) setupPractice(learning);
