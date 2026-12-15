// Vite configuration for the SimplySheet frontend.
//
// Vite is the development server and build tool. `npm run dev` serves the
// app on http://localhost:5173 with instant reload on save. `npm run build`
// writes an optimized static site to `dist/`, which the FastAPI backend
// serves at "/" when it exists.
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  // Adds JSX compilation and React Fast Refresh (edits keep component state).
  plugins: [react()],
  server: {
    port: 5173,
    // The proxy: any request the browser makes to /api/... on port 5173 is
    // forwarded to the FastAPI server on port 8000. From the browser's
    // point of view there is only one origin, so no CORS headers are needed,
    // and the frontend code can use relative URLs ("/api/scores") that also
    // work unchanged in production, where FastAPI serves both.
    proxy: {
      "/api": "http://localhost:8000",
    },
  },
});
