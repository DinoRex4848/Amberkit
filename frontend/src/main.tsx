import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "@fontsource-variable/inter";
import "./styles/base.css";
import "./styles/layout.css";
import "./styles/work.css";
import "./styles/settings.css";
import { App } from "./App";
import { MenuProvider } from "./lib/menu";
import { NotifyProvider } from "./lib/notify";
import { trackInputModality } from "./lib/modality";

trackInputModality();

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <NotifyProvider>
      <MenuProvider>
        <App />
      </MenuProvider>
    </NotifyProvider>
  </StrictMode>,
);
