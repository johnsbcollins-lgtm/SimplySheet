// Entry point: mounts the React app into <div id="root"> in index.html.
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App.jsx";
import "./App.css";

createRoot(document.getElementById("root")).render(
  // StrictMode runs extra checks in development only. Among other things it
  // mounts components twice to expose effects that forget to clean up.
  // That's why the polling and playback effects in this app all return
  // cleanup functions.
  <StrictMode>
    <App />
  </StrictMode>,
);
