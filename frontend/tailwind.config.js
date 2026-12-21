/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "ui-sans-serif", "system-ui", "-apple-system", "Segoe UI", "Roboto", "PingFang SC", "Microsoft YaHei", "Noto Sans SC", "sans-serif"],
      },
      colors: {
        brand: {
          50: "#eef4ff", 100: "#dae6ff", 200: "#bcd3ff", 500: "#3b6ef5",
          600: "#2754e6", 700: "#1f43c4", 900: "#172f7a",
        },
      },
      boxShadow: { card: "0 1px 2px rgba(16,24,40,.04), 0 1px 3px rgba(16,24,40,.06)" },
    },
  },
  plugins: [],
};
