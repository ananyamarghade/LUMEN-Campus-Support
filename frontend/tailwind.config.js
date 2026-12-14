export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        ink: "#0B2A3A",
        deep: "#032D42",
        lumenGreen: "#5ED34A",
        paper: "#F7F9F8",
        surface: "#FFFFFF",
        line: "#DCE4E1",
        amberTone: "#B7791F",
        infoTone: "#2B6CB0"
      },
      fontFamily: {
        heading: ['"Sora"', "sans-serif"],
        sans: ['"Inter"', "sans-serif"]
      }
    }
  },
  plugins: []
};
