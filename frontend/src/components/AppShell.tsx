"use client";

import React, { useEffect } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Archive,
  Briefcase,
  Building2,
  Calendar,
  CheckSquare,
  FileSignature,
  FileText,
  FolderKanban,
  LayoutDashboard,
  LogOut,
  Package,
  RefreshCw,
  ScrollText,
  Settings,
  ShieldCheck,
  Users,
  Warehouse,
} from "lucide-react";
import { useAuth } from "@/lib/auth-context";

interface NavItem {
  href: string;
  label: string;
  icon: React.ReactNode;
  anyPerms?: string[];
}

interface NavGroup {
  title: string;
  items: NavItem[];
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const { user, loading, lang, t, logout, switchLang, hasAnyPermission } = useAuth();
  const pathname = usePathname();
  const router = useRouter();

  useEffect(() => {
    if (!loading && !user) {
      router.replace("/login");
    }
  }, [loading, user, router]);

  if (loading || !user) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-slate-50 text-slate-600">
        Загрузка...
      </div>
    );
  }

  const groups: NavGroup[] = [
    {
      title: "",
      items: [
        {
          href: "/",
          label: t.nav.dashboard,
          icon: <LayoutDashboard className="w-4 h-4" />,
        },
      ],
    },
    {
      title: t.nav.crm,
      items: [
        {
          href: "/crm/deals",
          label: t.nav.deals,
          icon: <FolderKanban className="w-4 h-4" />,
          anyPerms: ["crm.deals.read"],
        },
        {
          href: "/crm/counterparties",
          label: t.nav.counterparties,
          icon: <Building2 className="w-4 h-4" />,
          anyPerms: ["crm.counterparties.read"],
        },
        {
          href: "/crm/objects",
          label: t.nav.objects,
          icon: <Briefcase className="w-4 h-4" />,
          anyPerms: ["crm.counterparties.read"],
        },
        {
          href: "/crm/schedules",
          label: t.nav.schedules,
          icon: <Calendar className="w-4 h-4" />,
          anyPerms: ["crm.deals.read"],
        },
      ],
    },
    {
      title: t.nav.documents,
      items: [
        {
          href: "/documents/approvals",
          label: t.nav.approvals,
          icon: <FileSignature className="w-4 h-4" />,
          anyPerms: ["documents.read", "documents.approve", "documents.sign_internal"],
        },
        {
          href: "/documents/contracts",
          label: t.nav.contracts,
          icon: <FileText className="w-4 h-4" />,
          anyPerms: ["documents.read"],
        },
        {
          href: "/documents/avr",
          label: t.nav.avr,
          icon: <FileText className="w-4 h-4" />,
          anyPerms: ["documents.read"],
        },
        {
          href: "/documents/invoices",
          label: t.nav.invoices,
          icon: <FileText className="w-4 h-4" />,
          anyPerms: ["billing.read"],
        },
        {
          href: "/documents/templates",
          label: t.nav.templates,
          icon: <FileText className="w-4 h-4" />,
          anyPerms: ["documents.templates.read"],
        },
      ],
    },
    {
      title: "",
      items: [
        {
          href: "/archive",
          label: t.nav.archive,
          icon: <Archive className="w-4 h-4" />,
          anyPerms: ["archive.read"],
        },
        {
          href: "/tasks",
          label: t.nav.tasks,
          icon: <CheckSquare className="w-4 h-4" />,
          anyPerms: ["tasks.read"],
        },
      ],
    },
    {
      title: t.nav.warehouse,
      items: [
        {
          href: "/warehouse/batches",
          label: t.nav.batches,
          icon: <Warehouse className="w-4 h-4" />,
          anyPerms: ["warehouse.read"],
        },
        {
          href: "/warehouse/movements",
          label: t.nav.movements,
          icon: <Package className="w-4 h-4" />,
          anyPerms: ["warehouse.read"],
        },
        {
          href: "/warehouse/purchases",
          label: t.nav.purchases,
          icon: <Package className="w-4 h-4" />,
          anyPerms: ["warehouse.purchase.create", "warehouse.purchase.approve"],
        },
        {
          href: "/warehouse/nomenclature",
          label: t.nav.nomenclature,
          icon: <Package className="w-4 h-4" />,
          anyPerms: ["warehouse.read"],
        },
      ],
    },
    {
      title: t.nav.hr,
      items: [
        {
          href: "/hr/employees",
          label: t.nav.employees,
          icon: <Users className="w-4 h-4" />,
          anyPerms: ["hr.read"],
        },
        {
          href: "/hr/brigades",
          label: t.nav.brigades,
          icon: <Users className="w-4 h-4" />,
          anyPerms: ["hr.read"],
        },
        {
          href: "/hr/medical",
          label: t.nav.medical,
          icon: <ShieldCheck className="w-4 h-4" />,
          anyPerms: ["hr.read"],
        },
        {
          href: "/hr/leaves",
          label: t.nav.leaves,
          icon: <Calendar className="w-4 h-4" />,
          anyPerms: ["hr.read"],
        },
      ],
    },
    {
      title: t.nav.admin,
      items: [
        {
          href: "/admin/users",
          label: t.nav.users,
          icon: <Users className="w-4 h-4" />,
          anyPerms: ["users.read"],
        },
        {
          href: "/admin/audit",
          label: t.nav.audit,
          icon: <ScrollText className="w-4 h-4" />,
          anyPerms: ["audit.read"],
        },
        {
          href: "/admin/sync-1c",
          label: t.nav.sync1c,
          icon: <RefreshCw className="w-4 h-4" />,
          anyPerms: ["sync_1c.read"],
        },
        {
          href: "/admin/settings",
          label: t.nav.settings,
          icon: <Settings className="w-4 h-4" />,
        },
      ],
    },
  ];

  return (
    <div className="min-h-screen flex bg-slate-50">
      <aside className="w-72 bg-slate-900 text-slate-100 flex flex-col shrink-0">
        <div className="p-4 border-b border-slate-800">
          <div className="font-bold text-sm tracking-wide text-emerald-400">{t.brand}</div>
          <div className="text-xs text-slate-400 mt-0.5">{t.brandSub}</div>
        </div>

        <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-4">
          {groups.map((group, gi) => {
            const visibleItems = group.items.filter(
              (item) => !item.anyPerms || hasAnyPermission(item.anyPerms)
            );
            if (visibleItems.length === 0) return null;

            return (
              <div key={gi}>
                {group.title && (
                  <div className="px-3 mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                    {group.title}
                  </div>
                )}
                <div className="space-y-0.5">
                  {visibleItems.map((item) => {
                    const active = pathname === item.href;
                    return (
                      <Link
                        key={item.href}
                        href={item.href}
                        className={`flex items-center gap-2.5 px-3 py-2 rounded-lg text-sm transition ${
                          active
                            ? "bg-emerald-600 text-white font-medium"
                            : "text-slate-300 hover:bg-slate-800 hover:text-white"
                        }`}
                      >
                        {item.icon}
                        <span className="truncate">{item.label}</span>
                      </Link>
                    );
                  })}
                </div>
              </div>
            );
          })}
        </nav>

        <div className="p-3 border-t border-slate-800 space-y-2">
          <div className="flex items-center justify-between px-2">
            <div className="min-w-0">
              <div className="text-sm font-medium truncate">{user.full_name}</div>
              <div className="text-xs text-slate-400 truncate">{user.roles.join(", ")}</div>
            </div>
            <div className="flex gap-1 shrink-0">
              <button
                type="button"
                onClick={() => switchLang("ru")}
                className={`px-2 py-0.5 text-xs rounded ${
                  lang === "ru" ? "bg-emerald-600 text-white" : "bg-slate-800 text-slate-300"
                }`}
              >
                RU
              </button>
              <button
                type="button"
                onClick={() => switchLang("kk")}
                className={`px-2 py-0.5 text-xs rounded ${
                  lang === "kk" ? "bg-emerald-600 text-white" : "bg-slate-800 text-slate-300"
                }`}
              >
                KZ
              </button>
            </div>
          </div>

          <button
            type="button"
            onClick={async () => {
              await logout();
              router.replace("/login");
            }}
            className="w-full flex items-center justify-center gap-2 px-3 py-2 rounded-lg text-sm bg-slate-800 hover:bg-slate-700 text-slate-200 transition"
          >
            <LogOut className="w-4 h-4" />
            <span>{t.logout}</span>
          </button>
        </div>
      </aside>

      <main className="flex-1 min-w-0 p-6 overflow-y-auto">{children}</main>
    </div>
  );
}
