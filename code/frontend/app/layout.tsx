import type { Metadata } from "next";
import { Toaster } from "sonner";
import { AppState } from "@/components/app-state";
import { OpsControls } from "@/components/ops-controls";
import { TopBar } from "@/components/top-bar";
import "./globals.css";

export const metadata: Metadata = {
  title: "NRW Command",
  description: "Water loss and leak prioritization for city utility control rooms",
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" className="dark">
      <body className="antialiased"
        style={{ fontFamily: "system-ui, Noto Sans Bengali, sans-serif" }}>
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
