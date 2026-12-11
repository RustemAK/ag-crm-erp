import type { Metadata } from "next";
import "./globals.css";
import { AiAssistantDrawer } from "@/components/AiAssistantDrawer";
import { AuthProvider } from "@/lib/auth-context";

export const metadata: Metadata = {
  title: "AG DISINFECTION SERVICES — CRM/ERP",
  description: "CRM/ERP система с модулем ЭЦП РК для ТОО «AG DISINFECTION SERVICES»",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="ru">
      <body>
        <AuthProvider>
          {children}
          <AiAssistantDrawer />
        </AuthProvider>
      </body>
    </html>
  );
}
