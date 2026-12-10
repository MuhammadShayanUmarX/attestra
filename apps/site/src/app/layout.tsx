import "@fontsource/instrument-serif/400.css";
import "@fontsource/instrument-serif/400-italic.css";
import "@fontsource-variable/geist";
import "@fontsource-variable/jetbrains-mono";
import "./globals.css";

import type { Metadata, Viewport } from "next";

export const metadata: Metadata = {
  title: "Attestra — Independent verification for AI-built software",
  description:
    "Seven agents audit every repository, prove each bug with a failing test, fix it, and hand it to a human expert to sign. Certificates your clients can verify.",
  icons: { icon: "/favicon.svg" },
  openGraph: {
    title: "Attestra — Ship AI-built apps your clients can trust",
    description: "Audit, prove, fix and certify AI-built code. Signed off by humans.",
    type: "website",
  },
};

export const viewport: Viewport = { themeColor: "#0C0E0D" };

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
