import type { Metadata, Viewport } from "next";
import localFont from "next/font/local";
import { AppProviders } from "@/components/providers";
import { MotionRoot } from "@/components/MotionRoot";
import { AppShell } from "@/components/layout/AppShell";
import "./globals.css";

const inter = localFont({
  src: [
    {
      path: "../../node_modules/@fontsource/inter/files/inter-latin-400-normal.woff2",
      weight: "400",
      style: "normal",
    },
    {
      path: "../../node_modules/@fontsource/inter/files/inter-latin-500-normal.woff2",
      weight: "500",
      style: "normal",
    },
    {
      path: "../../node_modules/@fontsource/inter/files/inter-latin-600-normal.woff2",
      weight: "600",
      style: "normal",
    },
    {
      path: "../../node_modules/@fontsource/inter/files/inter-latin-700-normal.woff2",
      weight: "700",
      style: "normal",
    },
  ],
  variable: "--font-inter",
  display: "swap",
  fallback: [
    "Segoe UI",
    "system-ui",
    "-apple-system",
    "BlinkMacSystemFont",
    "sans-serif",
  ],
});

const jetbrainsMono = localFont({
  src: [
    {
      path: "../../node_modules/@fontsource/jetbrains-mono/files/jetbrains-mono-latin-400-normal.woff2",
      weight: "400",
      style: "normal",
    },
    {
      path: "../../node_modules/@fontsource/jetbrains-mono/files/jetbrains-mono-latin-500-normal.woff2",
      weight: "500",
      style: "normal",
    },
  ],
  variable: "--font-jetbrains-mono",
  display: "swap",
  fallback: ["Cascadia Mono", "Consolas", "ui-monospace", "monospace"],
});

export const metadata: Metadata = {
  title: {
    default: "CloudCredit Lead Intelligence",
    template: "%s | CloudCredit Lead Intelligence",
  },
  description:
    "Automated AI-powered cloud credit lead discovery across LinkedIn, Quora, and Reddit for AWS Activate, GCP, and Azure startup opportunities.",
  applicationName: "CloudCredit Lead Intelligence",
  manifest: "/manifest.webmanifest",
  icons: {
    icon: [
      { url: "/icon.svg", type: "image/svg+xml" },
      { url: "/icons/icon-192.png", sizes: "192x192", type: "image/png" },
      { url: "/icons/icon-512.png", sizes: "512x512", type: "image/png" },
    ],
    apple: [{ url: "/icons/apple-touch-icon.png", sizes: "180x180", type: "image/png" }],
  },
  appleWebApp: {
    capable: true,
    statusBarStyle: "default",
    title: "CloudCredit",
  },
  openGraph: {
    title: "CloudCredit Lead Intelligence",
    description:
      "Discover, qualify, and export cloud credit buyers seeking AWS, Google Cloud, and Azure startup credits.",
    type: "website",
    siteName: "CloudCredit Lead Intelligence",
  },
  twitter: {
    card: "summary",
    title: "CloudCredit Lead Intelligence",
    description:
      "Automated AI-powered cloud credit lead discovery across LinkedIn, Quora, and Reddit.",
  },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#F6F8FB" },
    { media: "(prefers-color-scheme: dark)", color: "#0A1020" },
  ],
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html
      lang="en"
      className={`${inter.variable} ${jetbrainsMono.variable}`}
      suppressHydrationWarning
    >
      <body className="min-h-dvh font-sans antialiased">
        <MotionRoot>
          <AppProviders>
            <AppShell>{children}</AppShell>
          </AppProviders>
        </MotionRoot>
      </body>
    </html>
  );
}
