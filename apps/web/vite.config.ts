import { defineConfig, searchForWorkspaceRoot } from "vite";
import react from "@vitejs/plugin-react";
import basicSsl from "@vitejs/plugin-basic-ssl";
import os from "os";
import path from "path";

// HTTPS opcional en dev: VITE_DEV_HTTPS=1 habilita cert autofirmado.
// Necesario para APIs de navegador que exigen origen seguro (geolocalización
// en telemetría) cuando se accede por IP de LAN en lugar de localhost.
const devHttps = process.env.VITE_DEV_HTTPS === "1";

function resolveLanHost() {
  for (const addresses of Object.values(os.networkInterfaces())) {
    for (const address of addresses ?? []) {
      if (address.family === "IPv4" && !address.internal) {
        return address.address;
      }
    }
  }

  return undefined;
}

const devPort = Number(process.env.VITE_DEV_PORT ?? "5173");
const hmrHost = process.env.VITE_HMR_HOST ?? resolveLanHost();
// Destino del proxy /api. Por defecto 8010 (dev local); se puede apuntar a
// otro puerto/host con VITE_API_PROXY_TARGET.
const apiProxyTarget =
  process.env.VITE_API_PROXY_TARGET ?? "http://127.0.0.1:8010";
// API pública de consulta fiscal (servicio Rust). Debe ir antes del proxy /api.
const fiscalPublicApiTarget =
  process.env.VITE_FISCAL_PUBLIC_API_TARGET ?? "http://127.0.0.1:9119";
// HMR detras de un proxy HTTPS (p. ej. tailscale serve): wss + puerto externo.
const hmrProtocol = process.env.VITE_HMR_PROTOCOL;
const hmrClientPort = process.env.VITE_HMR_CLIENT_PORT
  ? Number(process.env.VITE_HMR_CLIENT_PORT)
  : devPort;

// Plugins y packages importan bare deps (react, leaflet, etc.) que viven
// en apps/web/node_modules. En dev, optimizeDeps los resuelve desde el
// root del proyecto; en build, rollup resuelve desde el importer
// (plugins/...) y no los encuentra. Los aliases fuerzan la resolucion.
const BARE_DEP_ALIASES = [
  "react",
  "react-dom",
  "react-dom/client",
  "react-dom/server",
  "react-router-dom",
  "@tanstack/react-query",
  "leaflet",
  "react-leaflet",
  "lucide-react",
  "clsx",
  "tailwind-merge",
  "sonner",
  "zustand",
  "@react-pdf-viewer/core",
  "@zxing/browser",
  "jspdf",
];

const nodeModulesAliases = Object.fromEntries(
  BARE_DEP_ALIASES.map((name) => [
    name,
    path.resolve(__dirname, `./node_modules/${name}`),
  ])
);

export default defineConfig({
  plugins: [react(), ...(devHttps ? [basicSsl()] : [])],
  optimizeDeps: {
    exclude: ["zustand"],
  },
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
      "@systutor/sdk/frontend": path.resolve(__dirname, "../../vendor/systutor-core/src/systutor/sdk/frontend/index.ts"),
      "@systutor/shell": path.resolve(__dirname, "../../vendor/systutor-shell/src"),
      "@systutor/themes": path.resolve(__dirname, "../../vendor/systutor-themes/src"),
      "zustand/react": path.resolve(__dirname, "./node_modules/zustand/esm/react.mjs"),
      "zustand/vanilla": path.resolve(__dirname, "./node_modules/zustand/esm/vanilla.mjs"),
      ...nodeModulesAliases,
    },
  },
  server: {
    port: devPort,
    host: true,
    strictPort: true,
    ...(devHttps ? { https: {} } : {}),
    hmr: hmrHost
      ? {
          host: hmrHost,
          clientPort: hmrClientPort,
          ...(hmrProtocol ? { protocol: hmrProtocol } : {}),
        }
      : undefined,
    fs: {
      allow: [searchForWorkspaceRoot(process.cwd())],
    },
    proxy: {
      "/api/v1/public/fiscal": {
        target: fiscalPublicApiTarget,
        changeOrigin: true,
      },
      "/api": {
        target: apiProxyTarget,
        changeOrigin: true,
      },
    },
  },
  preview: {
    port: 4173,
    host: true,
    strictPort: true,
    proxy: {
      "/api/v1/public/fiscal": {
        target: fiscalPublicApiTarget,
        changeOrigin: true,
      },
      "/api": {
        target: apiProxyTarget,
        changeOrigin: true,
      },
    },
  },
});
