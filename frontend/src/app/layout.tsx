import type { Metadata } from "next";
import "./globals.css";
import { TelemetryProvider } from "@/components/TelemetryProvider";
import { AppShell } from "@/components/AppShell";

export const metadata: Metadata = {
  title: "MarginRadar | Enterprise FinOps & Retention Telemetry",
  description:
    "Unified SaaS Margin Protection Command Center correlating CloudLeak spend anomalies and ChurnRadar enterprise tenant telemetry.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-screen bg-[#09090B] font-sans text-zinc-100 antialiased selection:bg-zinc-700 selection:text-zinc-100">
        <TelemetryProvider>
          <AppShell>{children}</AppShell>
        </TelemetryProvider>
      </body>
    </html>
  );
}
