"use client";

import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import { DataSourcesPanel, ReadinessPanel } from "@/lib/readiness";
import { useMe } from "@/lib/session";
import { Loading, PageHeader, PageTabs } from "@/lib/ui";

type Tab = "checklist" | "data";

export default function ReadinessPage() {
  return <Suspense fallback={<Loading />}><Readiness /></Suspense>;
}

function Readiness() {
  const me = useMe();
  const params = useSearchParams();
  const [tab, setTab] = useState<Tab>((params.get("tab") as Tab) || "checklist");
  if (!me) return <Loading />;
  return (<>
    <PageHeader title="Launch readiness"
      sub="What still stands between this platform and real client money for the Jan–Feb 2027 fund launch. Paper trading only until every blocked item is cleared." />
    <PageTabs value={tab} onChange={setTab} tabs={[{ id: "checklist", label: "Checklist" }, { id: "data", label: "Data sources" }]} />
    {tab === "checklist" && <ReadinessPanel />}
    {tab === "data" && <DataSourcesPanel canImport={me.role !== "client"} />}
  </>);
}
