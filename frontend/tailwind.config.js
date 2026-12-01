/** Colours come from CSS variables set from the active client's branding (white-label). */
const v = (name) => `rgb(var(--c-${name}) / <alpha-value>)`;

export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      colors: {
        bg: v("bg"), surface: v("surface"), surface2: v("surface2"), line: v("line"),
        ink: v("ink"), strong: v("strong"), muted: v("muted"), brand: v("brand"),
        hot: v("hot"), warm: v("warm"), cold: v("cold"), danger: v("danger"),
      },
      fontFamily: {
        sans: ["Segoe UI", "Inter", "system-ui", "-apple-system", "Roboto", "Arial", "sans-serif"],
      },
      boxShadow: { card: "0 1px 0 0 rgb(255 255 255 / 0.04) inset, 0 8px 24px -12px rgb(0 0 0 / 0.6)" },
    },
  },
  plugins: [],
};
