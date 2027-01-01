/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "#000000",
        card: "#0B0B0F",
        sheet: "#14141B",
        elevated: "#1E1E28",
        accent: "#E50914",
        success: "#22C55E",
        warn: "#F59E0B"
      },
      fontFamily: {
        display: ["Outfit", "system-ui", "sans-serif"],
        sans: ["Inter", "system-ui", "sans-serif"]
      }
    }
  },
  plugins: []
};
