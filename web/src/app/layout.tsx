import type { Metadata, Viewport } from "next";
import { DM_Sans, Fraunces, JetBrains_Mono } from "next/font/google";

import { DEFAULT_THEME, THEME_INIT_SCRIPT, THEMES } from "@/lib/theme";

import "./globals.css";

// A warm editorial serif for headings over a clean geometric sans for the interface.
const fraunces = Fraunces({ variable: "--font-fraunces", subsets: ["latin"], axes: ["opsz", "SOFT"] });
const dmSans = DM_Sans({ variable: "--font-dm-sans", subsets: ["latin"] });
const jetbrainsMono = JetBrains_Mono({
  variable: "--font-jetbrains-mono",
  subsets: ["latin"],
  weight: ["400", "500"],
});

export const metadata: Metadata = {
  title: "Table Finder",
  description: "AI restaurant recommendations for Bangalore, each with a reason it fits you.",
};

export const viewport: Viewport = {
  // The theme switcher updates this to the chosen theme's ground.
  themeColor: THEMES.find((t) => t.id === DEFAULT_THEME)?.canvas,
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="en-IN"
      data-theme={DEFAULT_THEME}
      // The inline script below may change data-theme before React hydrates.
      suppressHydrationWarning
      className={`${fraunces.variable} ${dmSans.variable} ${jetbrainsMono.variable} h-full`}
    >
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_INIT_SCRIPT }} />
      </head>
      <body className="min-h-full">{children}</body>
    </html>
  );
}
