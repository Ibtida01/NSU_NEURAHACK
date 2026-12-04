import type { Metadata } from "next";
import { Hind_Siliguri, Inter, Roboto_Mono } from "next/font/google";
import { Toaster } from "sonner";
import { AppState } from "@/components/app-state";
import { OpsControls } from "@/components/ops-controls";
import { TopBar } from "@/components/top-bar";
import "./globals.css";

const sans = Inter({ variable: "--font-inter", subsets: ["latin"], weight: ["400", "500", "600"] });
const mono = Roboto_Mono({ variable: "--font-roboto-mono", subsets: ["latin"], weight: ["400", "500"] });
const bangla = Hind_Siliguri({ variable: "--font-hind", subsets: ["bengali"], weight: ["400", "500", "600"] });

export const metadata: Metadata = {
  title: "NRW Command",
  description: "Water loss and leak prioritization for city utility control rooms",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className="dark">
      <body className={`${sans.variable} ${mono.variable} ${bangla.variable} antialiased`}
        style={{ fontFamily: "var(--font-inter), var(--font-hind), sans-serif" }}>
        <AppState>
          <TopBar />
          <main className="px-4 pb-24 pt-2">{children}</main>
          <OpsControls />
          <Toaster theme="dark" position="top-center" richColors />
        </AppState>
      </body>
    </html>
  );
}
