import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: "class",
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        scira: {
          bg: "#FAF9F7",
          sidebar: "#F2F1EE",
          border: "#E6E4DF",
          pill: "#E8E6E1",
          ink: "#1A1918",
          muted: "#6E6C67",
          espresso: "#5B463C",
          espressoHover: "#4A3830",
          amberBg: "#FBE8D3",
          amberText: "#8C4E19",
          darkBg: "#141413",
          darkSidebar: "#1B1B19",
          darkCard: "#21211E",
          darkBorder: "#2D2C29",
        },
      },
    },
  },
  plugins: [],
};

export default config;
