import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Athena Agent Platform",
  description: "Multi-tenant, high-concurrency ReAct Agent Platform Console",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="zh-CN">
      <body className="min-h-screen antialiased">{children}</body>
    </html>
  );
}
