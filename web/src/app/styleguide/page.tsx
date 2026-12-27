"use client";

import { useState } from "react";
import Link from "next/link";
import { ArrowLeft, Landmark, MapPin, Plus, ShieldCheck } from "lucide-react";
import {
  Button,
  Card,
  EmptyState,
  ErrorState,
  FilingStatusBadge,
  Input,
  Modal,
  Select,
  Skeleton,
  SlaTimer,
  StatusBadge,
  Table,
  Timeline,
  Toast,
  UrgencyBadge,
  WorkflowStatusBadge,
} from "@/components/ui";
import type { TimelineEventItem } from "@/lib/types";

interface SampleRow {
  id: string;
  ward: string;
  category: string;
  slaPct: string;
  status: "SUBMITTED" | "RESOLVED_PENDING_VERIFICATION" | "VERIFIED_CLOSED";
}

const SAMPLE_ROWS: SampleRow[] = [
  {
    id: "INC-101",
    ward: "SAMPLE Ward 1 (NW)",
    category: "Garbage",
    slaPct: "42.0%",
    status: "SUBMITTED",
  },
  {
    id: "INC-102",
    ward: "SAMPLE Ward 2 (NE)",
    category: "Water & Sewage",
    slaPct: "88.5%",
    status: "RESOLVED_PENDING_VERIFICATION",
  },
  {
    id: "INC-103",
    ward: "SAMPLE Ward 3 (SW)",
    category: "Streetlight",
    slaPct: "31.2%",
    status: "VERIFIED_CLOSED",
  },
];

const SAMPLE_TIMELINE: TimelineEventItem[] = [
  {
    id: "ev-1",
    from_status: null,
    to_status: "SUBMITTED",
    reason: "Initial citizen report",
    created_at: "2026-12-27T04:30:00Z",
  },
  {
    id: "ev-2",
    from_status: "SUBMITTED",
    to_status: "ASSIGNED",
    reason: "Assigned to ward engineer",
    created_at: "2026-12-27T06:00:00Z",
  },
  {
    id: "ev-3",
    from_status: "ASSIGNED",
    to_status: "RESOLVED_PENDING_VERIFICATION",
    reason: "Repair photo uploaded",
    created_at: "2026-12-27T09:15:00Z",
  },
  {
    id: "ev-4",
    from_status: "RESOLVED_PENDING_VERIFICATION",
    to_status: "VERIFIED_CLOSED",
    reason: "Verified by citizen",
    created_at: "2026-12-27T11:00:00Z",
  },
];

const COLOR_TOKENS = [
  { token: "navy", bgClass: "bg-navy", textClass: "text-surface", role: "Headers, sidebar" },
  { token: "primary", bgClass: "bg-primary", textClass: "text-surface", role: "Primary actions" },
  { token: "primary-hover", bgClass: "bg-primary-hover", textClass: "text-surface", role: "Primary hover" },
  { token: "background", bgClass: "bg-background", textClass: "text-text", role: "Page canvas" },
  { token: "surface", bgClass: "bg-surface", textClass: "text-text", role: "Cards, tables" },
  { token: "border", bgClass: "bg-border", textClass: "text-text", role: "Borders, dividers" },
  { token: "text", bgClass: "bg-text", textClass: "text-surface", role: "Primary text" },
  { token: "muted", bgClass: "bg-muted", textClass: "text-surface", role: "Secondary text" },
  { token: "status-green", bgClass: "bg-status-green", textClass: "text-surface", role: "Verified / <75%" },
  { token: "status-amber", bgClass: "bg-status-amber", textClass: "text-surface", role: "Pending / 75–99%" },
  { token: "status-red", bgClass: "bg-status-red", textClass: "text-surface", role: "Breach / Error" },
  { token: "status-info", bgClass: "bg-status-info", textClass: "text-surface", role: "Info / Active" },
];

export default function StyleguidePage() {
  const [modalOpen, setModalOpen] = useState(false);
  const [toastVisible, setToastVisible] = useState(true);
  const [inputVal, setInputVal] = useState("");
  const [selectVal, setSelectVal] = useState("pothole");

  return (
    <div className="min-h-screen bg-background text-text">
      <header className="bg-navy text-surface border-b border-border">
        <div className="mx-auto flex min-h-[64px] w-full max-w-5xl items-center justify-between gap-4 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-3">
            <Landmark className="h-6 w-6 shrink-0" aria-hidden="true" />
            <div>
              <h1 className="text-xl font-semibold leading-tight">
                Civic Design System · Styleguide
              </h1>
              <p className="text-sm text-surface">
                All DESIGN.md tokens, typography, and component states
              </p>
            </div>
          </div>

          <Link
            href="/"
            className="inline-flex min-h-[44px] items-center gap-2 rounded-control border border-surface px-3 py-2 text-sm font-medium text-surface transition-colors hover:bg-primary focus-visible:outline-2 focus-visible:outline-surface"
          >
            <ArrowLeft className="h-4 w-4" aria-hidden="true" />
            <span>Back to Report</span>
          </Link>
        </div>
      </header>

      <main className="mx-auto w-full max-w-5xl space-y-6 px-4 py-6 sm:px-6 sm:py-8">
        <Card
          title="1. Colour Tokens & Typography"
          subtitle="Named Tailwind tokens only. Inter + Noto Sans Devanagari scale: 14, 16, 20, 24, 32 px."
        >
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 md:grid-cols-4">
            {COLOR_TOKENS.map((item) => (
              <div
                key={item.token}
                className="overflow-hidden rounded-control border border-border bg-surface"
              >
                <div className={`px-3 py-4 text-sm font-semibold ${item.bgClass} ${item.textClass}`}>
                  {item.token}
                </div>
                <div className="px-3 py-2 text-sm text-muted">{item.role}</div>
              </div>
            ))}
          </div>

          <div className="mt-6 space-y-2 border-t border-border pt-4">
            <p className="text-3xl font-semibold text-text">32px Display Heading · शिकायत दर्ज करें</p>
            <p className="text-2xl font-semibold text-text">24px Section Heading · Kanpur Civic Portal</p>
            <p className="text-xl font-semibold text-text">20px Card Title · Incident Summary</p>
            <p className="text-base text-text">16px Body Copy · Plain language instructions for citizens.</p>
            <p className="text-sm text-muted tabular-nums">14px Metadata · 26.4499, 80.3319 · 74.99%</p>
          </div>
        </Card>

        <Card
          title="2. Buttons"
          subtitle="Touch targets 44 px or larger. Variants: primary, secondary, ghost, danger, loading, disabled."
        >
          <div className="flex flex-wrap gap-3">
            <Button variant="primary" leftIcon={<Plus className="h-4 w-4" aria-hidden="true" />}>
              Primary Action
            </Button>
            <Button variant="secondary">Secondary Action</Button>
            <Button variant="ghost">Ghost Action</Button>
            <Button variant="danger">Danger Action</Button>
            <Button variant="primary" loading>
              Loading State
            </Button>
            <Button variant="primary" disabled>
              Disabled State
            </Button>
          </div>
        </Card>

        <Card title="3. Inputs & Selects" subtitle="Default, hint, error, and disabled states.">
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <Input
              label="Phone Number"
              placeholder="9876543210"
              value={inputVal}
              onChange={(e) => setInputVal(e.target.value)}
              hint="10-digit Indian mobile number"
              required
            />
            <Input
              label="OTP Code (Error State)"
              defaultValue="12"
              error="Enter the 6-digit verification code"
            />
            <Select
              label="Category"
              value={selectVal}
              onChange={(e) => setSelectVal(e.target.value)}
              options={[
                { value: "garbage", label: "Garbage (12h SLA)" },
                { value: "water_sewage", label: "Water & Sewage (24h SLA)" },
                { value: "pothole", label: "Pothole (72h SLA)" },
                { value: "streetlight", label: "Streetlight (48h SLA)" },
                { value: "other", label: "Other (72h SLA)" },
              ]}
              hint="Determines default resolution SLA"
            />
            <Input label="Disabled Field" value="Kanpur Pilot" disabled />
          </div>
        </Card>

        <Card
          title="4. StatusBadge & SlaTimer"
          subtitle="Colour is always paired with a text label and Lucide icon."
        >
          <div className="flex flex-wrap gap-2">
            <WorkflowStatusBadge status="SUBMITTED" />
            <WorkflowStatusBadge status="ASSIGNED" />
            <WorkflowStatusBadge status="RESOLVED_PENDING_VERIFICATION" />
            <WorkflowStatusBadge status="VERIFIED_CLOSED" />
            <WorkflowStatusBadge status="UNVERIFIED_CLOSED" />
            <WorkflowStatusBadge status="REOPENED" />
            <WorkflowStatusBadge status="REJECTED" />
          </div>

          <div className="mt-4 flex flex-wrap gap-2">
            <UrgencyBadge urgency="Low" />
            <UrgencyBadge urgency="Medium" />
            <UrgencyBadge urgency="High" />
            <UrgencyBadge urgency="Critical" />
            <FilingStatusBadge status="NOT_STARTED" />
            <FilingStatusBadge status="FILED" />
            <StatusBadge
              tone="info"
              label="Ward Assigned"
              icon={<MapPin className="h-4 w-4 shrink-0" aria-hidden="true" />}
            />
          </div>

          <div className="mt-6 grid grid-cols-1 gap-4 md:grid-cols-2">
            <SlaTimer
              percent={42.5}
              band="GREEN"
              elapsedSeconds={5.1 * 3600}
              allowedSeconds={12 * 3600}
            />
            <SlaTimer
              percent={85.0}
              band="AMBER"
              elapsedSeconds={20.4 * 3600}
              allowedSeconds={24 * 3600}
            />
            <SlaTimer
              percent={115.0}
              band="RED"
              elapsedSeconds={27.6 * 3600}
              allowedSeconds={24 * 3600}
              autoEscalated
            />
            <SlaTimer
              percent={30.0}
              band="GREEN"
              elapsedSeconds={3.6 * 3600}
              allowedSeconds={12 * 3600}
              isClockStopped
            />
          </div>
        </Card>

        <Card title="5. Timeline & Table" subtitle="Asia/Kolkata timestamps and tabular numerals.">
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <div>
              <h3 className="mb-3 text-base font-semibold text-text">Status Timeline</h3>
              <Timeline events={SAMPLE_TIMELINE} />
            </div>
            <div>
              <h3 className="mb-3 text-base font-semibold text-text">SAMPLE Incidents Table</h3>
              <Table
                caption="SAMPLE incidents table"
                rows={SAMPLE_ROWS}
                rowKey={(r) => r.id}
                columns={[
                  { key: "id", header: "ID", render: (r) => <span className="font-mono">{r.id}</span> },
                  { key: "ward", header: "Ward", render: (r) => r.ward },
                  { key: "sla", header: "SLA", align: "right", render: (r) => r.slaPct },
                  {
                    key: "status",
                    header: "Status",
                    render: (r) => <WorkflowStatusBadge status={r.status} />,
                  },
                ]}
              />
            </div>
          </div>
        </Card>

        <Card title="6. Modal, Toast, EmptyState, ErrorState & Skeleton">
          <div className="space-y-4">
            <div className="flex flex-wrap gap-3">
              <Button onClick={() => setModalOpen(true)}>Open Modal</Button>
              <Button variant="secondary" onClick={() => setToastVisible(true)}>
                Show Toast
              </Button>
            </div>

            {toastVisible && (
              <Toast
                tone="success"
                title="Draft saved locally"
                message="You can refresh or go back without losing your report."
                onDismiss={() => setToastVisible(false)}
              />
            )}

            <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
              <EmptyState
                title="No incidents in queue"
                description="All reports for this ward have been resolved or verified."
                icon={<ShieldCheck className="h-6 w-6" aria-hidden="true" />}
              />
              <ErrorState
                title="Unable to reach server"
                message="Check your internet connection and retry with the same idempotency key."
                code="NETWORK_ERROR"
                onRetry={() => {}}
              />
            </div>

            <div className="rounded-control border border-border bg-surface p-4">
              <p className="mb-2 text-sm font-medium text-muted">Skeleton Loading State</p>
              <Skeleton lines={3} />
            </div>
          </div>
        </Card>
      </main>

      <Modal
        open={modalOpen}
        onClose={() => setModalOpen(false)}
        title="Confirm Action"
        description="Modals use 12 px radius, a 44 px close target, and close on Escape."
        footer={
          <>
            <Button variant="secondary" onClick={() => setModalOpen(false)}>
              Cancel
            </Button>
            <Button onClick={() => setModalOpen(false)}>Confirm</Button>
          </>
        }
      >
        <p className="text-sm text-text">
          Modal dialog content rendered cleanly with WCAG AA contrast.
        </p>
      </Modal>
    </div>
  );
}
