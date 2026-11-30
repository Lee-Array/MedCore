import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "medcore · 临床循证科研检索",
  description: "面向医生的高精准医学文献检索与循证科研工作台",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="zh-CN" suppressHydrationWarning>
      <body className="min-h-screen overflow-hidden bg-scira-bg text-scira-ink dark:bg-scira-darkBg dark:text-[#ECEAE4]">
        {children}
      </body>
    </html>
  );
}
