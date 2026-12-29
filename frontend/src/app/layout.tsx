import type { Metadata } from "next";
import { AppProviders } from "@/components/providers/app-providers";
import "./globals.css";
import "./omni-workspace.css";
import "./design-system.css";

export const metadata: Metadata = {
  title: "OmniAI — Your AI Workforce",
  description:
    "One intelligent workspace. Ten specialized AI agents. Turn complex ideas into completed work.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body>
        <AppProviders>{children}</AppProviders>
      </body>
    </html>
  );
}