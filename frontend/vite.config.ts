import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      "@": `${import.meta.dirname}/src`,
    },
  },
  build: {
    outDir: "../bff/shell",
    emptyOutDir: true,
    target: "es2020",
    chunkSizeWarningLimit: 600,
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (!id.includes("node_modules")) return;
          // React core — always loaded, long-cached
          if (id.includes("react-dom") || id.includes("react-router") || /\/react\//.test(id)) {
            return "vendor-react";
          }
          // Data-fetching
          if (id.includes("@tanstack")) return "vendor-query";
          // Headless UI primitives
          if (id.includes("@radix-ui")) return "vendor-radix";
          // Icon set (tree-shaken per page but large manifest)
          if (id.includes("lucide-react")) return "vendor-lucide";
          // Charting (heavy, only used in a few pages)
          if (id.includes("recharts") || id.includes("/d3-")) return "vendor-charts";
          // i18n runtime
          if (id.includes("i18next") || id.includes("react-i18next")) return "vendor-i18n";
          // Rich-text (marked + DOMPurify — KB page only)
          if (id.includes("marked") || id.includes("dompurify")) return "vendor-richtext";
          // QR code — MFA page only
          if (id.includes("qrcode")) return "vendor-qrcode";
          // All remaining node_modules
          return "vendor";
        },
      },
    },
  },
  server: {
    port: parseInt(process.env["PORT"] ?? "5173"),
    proxy: {
      "/api": "http://localhost:8080",
      "/auth": "http://localhost:8080",
    },
  },
});
