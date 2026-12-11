import type { Metadata } from "next";
import type { ReactNode } from "react";
import { Shell } from "@/lib/session";
import "@fontsource-variable/inter";
import "./globals.css";

export const metadata: Metadata = { title: "Fund Manager Platform" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en-IN">
      <body>
        <Shell>{children}</Shell>
      </body>
    </html>
  );
}
