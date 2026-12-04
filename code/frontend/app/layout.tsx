import type { Metadata } from "next";
import { IBM_Plex_Mono, IBM_Plex_Sans, Noto_Sans_Bengali } from "next/font/google";
import { Toaster } from "sonner";
import { AppState } from "@/components/app-state";
import { OpsControls } from "@/components/ops-controls";
import { TopBar } from "@/components/top-bar";
import "./globals.css";

const sans = IBM_Plex_Sans({ variable: "--font-plex", subsets: ["latin"], weight: ["400", "500", "600", "700"] });
const mono = IBM_Plex_Mono({ variable: "--font-plex-mono", subsets: ["latin"], weight: ["400", "500"] });
const bangla = Noto_Sans_Bengali({ variable: "--font-bangla", subsets: ["bengali"], weight: ["400", "500", "600"] });

export const metadata: Metadata = {
  title: "NRW Command",
  description: "Water loss and leak prioritization for city utility control rooms",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className="dark">
      <body className={`${sans.variable} ${mono.variable} ${bangla.variable} antialiased`}
        style={{ fontFamily: "var(--font-plex), var(--font-bangla), sans-serif" }}>
        <AppState>
          <TopBar />
          <main className="mx-auto max-w-[1500px] px-4 py-8 md:px-8">{children}</main>
          <OpsControls />
          <Toaster theme="dark" position="top-center" richColors />
        </AppState>
      </body>
    </html>
  );
}
