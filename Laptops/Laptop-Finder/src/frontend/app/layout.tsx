import type { Metadata, Viewport } from "next";
import { Instrument_Sans } from "next/font/google";
import { ChatProvider } from "@/components/app/ChatProvider";
import { AppShell } from "@/components/app/AppShell";
import "./styles/tokens.css";
import "./styles/components.css";
import "./styles/app.css";

// Instrument Sans at 400, 500 and 600, self-hosted (the design system's only family).
const sans = Instrument_Sans({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  variable: "--font-instrument",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Laptop Finder",
  description: "Choose a laptop from our catalogue of notebooks priced on idealo.it, with Notebookcheck datasheets.",
};
export const viewport: Viewport = { width: "device-width", initialScale: 1, viewportFit: "cover" };

// data-theme follows prefers-color-scheme, set before paint so there is no flash.
const theme = `(function(){try{var m=matchMedia('(prefers-color-scheme: dark)');var s=function(){document.documentElement.setAttribute('data-theme',m.matches?'dark':'light')};s();m.addEventListener('change',s)}catch(e){}})()`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={sans.variable} data-theme="light" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: theme }} />
      </head>
      <body>
        <ChatProvider>
          <AppShell>{children}</AppShell>
        </ChatProvider>
      </body>
    </html>
  );
}
