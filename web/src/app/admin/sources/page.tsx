"use client";

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { api, detailMessage } from "@/lib/api";
import type {
  AdminSource,
  AdminSyncRun,
  AdminWorkerRun,
  AdminTask,
  Budget,
  Alert as AlertType,
} from "@/lib/types";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Progress } from "@/components/ui/progress";
import { Switch } from "@/components/ui/switch";
import { Skeleton } from "@/components/ui/skeleton";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { toast } from "sonner";
import {
  Play,
  TestTube,
  RefreshCw,
  AlertTriangle,
  CheckCircle,
  XCircle,
  Pause,
  ExternalLink,
} from "lucide-react";

function timeAgo(date: string | null) {
  if (!date) return "never";
  const diff = Date.now() - new Date(date).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  return `${Math.floor(hrs / 24)}d ago`;
}

function SourcesTab() {
  const qc = useQueryClient();
  const { data: sources, isLoading } = useQuery({
    queryKey: ["admin", "sources"],
    queryFn: () => api.get<AdminSource[]>("/admin/sources"),
  });

  const toggleSource = useMutation({
    mutationFn: ({ key, enabled }: { key: string; enabled: boolean }) =>
      api.patch(`/admin/sources/${key}`, { enabled }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["admin", "sources"] }),
  });

  const testSource = useMutation({
    mutationFn: (key: string) => api.post(`/admin/sources/${key}/test`),
    onSuccess: () => toast.success("Test enqueued"),
    onError: (e) => toast.error(detailMessage((e as { body?: unknown }).body, "Failed")),
  });

  const runSource = useMutation({
    mutationFn: (key: string) => api.post(`/admin/sources/${key}/run`),
    onSuccess: () => toast.success("Run enqueued"),
    onError: (e) => toast.error(detailMessage((e as { body?: unknown }).body, "Failed")),
  });

  if (isLoading) return <Skeleton className="h-64" />;

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b text-left">
            <th className="p-2">Source</th>
            <th className="p-2">Tier</th>
            <th className="p-2">Enabled</th>
            <th className="p-2">Status</th>
            <th className="p-2">Last Attempt</th>
            <th className="p-2">Count</th>
            <th className="p-2">Failures</th>
            <th className="p-2">Actions</th>
          </tr>
        </thead>
        <tbody>
          {(sources ?? []).map((s) => (
            <tr key={s.key} className="border-b">
              <td className="p-2 font-medium">{s.key}</td>
              <td className="p-2">
                <Badge variant="outline">T{s.tier}</Badge>
              </td>
              <td className="p-2">
                <Switch
                  checked={s.enabled}
                  onCheckedChange={(v) =>
                    toggleSource.mutate({ key: s.key, enabled: v })
                  }
                />
              </td>
              <td className="p-2">
                {s.paused ? (
                  <Badge variant="destructive" className="gap-1">
                    <Pause className="h-3 w-3" />
                    Paused
                  </Badge>
                ) : s.enabled ? (
                  <Badge variant="default" className="gap-1">
                    <CheckCircle className="h-3 w-3" />
                    Active
                  </Badge>
                ) : (
                  <Badge variant="secondary">Disabled</Badge>
                )}
              </td>
              <td className="p-2 text-muted-foreground">
                {timeAgo(s.last_attempt_at)}
              </td>
              <td className="p-2">{s.last_count ?? "—"}</td>
              <td className="p-2">
                {s.consecutive_failures > 0 ? (
                  <Badge variant="destructive">{s.consecutive_failures}</Badge>
                ) : (
                  "0"
                )}
              </td>
              <td className="p-2">
                <div className="flex gap-1">
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => testSource.mutate(s.key)}
                    title="Test"
                  >
                    <TestTube className="h-3 w-3" />
                  </Button>
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => runSource.mutate(s.key)}
                    title="Run"
                  >
                    <Play className="h-3 w-3" />
                  </Button>
                </div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {(sources ?? []).some((s) => s.last_error) && (
        <div className="mt-4 space-y-2">
          <h3 className="text-sm font-medium">Recent Errors</h3>
          {(sources ?? [])
            .filter((s) => s.last_error)
            .map((s) => (
              <Alert key={s.key} variant="destructive">
                <AlertDescription>
                  <strong>{s.key}:</strong> {s.last_error}
                  {s.paused_reason && (
                    <span className="ml-2 text-xs">({s.paused_reason})</span>
                  )}
                </AlertDescription>
              </Alert>
            ))}
        </div>
      )}
    </div>
  );
}

function RunsTab() {
  const { data: syncRuns, isLoading: syncLoading } = useQuery({
    queryKey: ["admin", "sync-runs"],
    queryFn: () => api.get<AdminSyncRun[]>("/admin/sync-runs"),
  });

  const { data: workerRuns, isLoading: workerLoading } = useQuery({
    queryKey: ["admin", "worker-runs"],
    queryFn: () => api.get<AdminWorkerRun[]>("/admin/worker-runs"),
  });

  if (syncLoading || workerLoading) return <Skeleton className="h-64" />;

  return (
    <div className="space-y-6">
      <div>
        <h3 className="text-sm font-medium mb-2">Worker Runs</h3>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b text-left">
                <th className="p-2">Status</th>
                <th className="p-2">Trigger</th>
                <th className="p-2">Completed</th>
                <th className="p-2">Failed</th>
                <th className="p-2">Started</th>
                <th className="p-2">Link</th>
              </tr>
            </thead>
            <tbody>
              {(workerRuns ?? []).map((r) => (
                <tr key={r.id} className="border-b">
                  <td className="p-2">
                    <Badge
                      variant={
                        r.status === "completed" ? "default" : "destructive"
                      }
                    >
                      {r.status}
                    </Badge>
                  </td>
                  <td className="p-2">{r.trigger}</td>
                  <td className="p-2">{r.tasks_completed}</td>
                  <td className="p-2">{r.tasks_failed}</td>
                  <td className="p-2 text-muted-foreground">
                    {timeAgo(r.started_at)}
                  </td>
                  <td className="p-2">
                    {r.github_run_url && (
                      <a
                        href={r.github_run_url}
                        target="_blank"
                        rel="noopener noreferrer"
                      >
                        <ExternalLink className="h-3 w-3" />
                      </a>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div>
        <h3 className="text-sm font-medium mb-2">Sync Runs</h3>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b text-left">
                <th className="p-2">Source</th>
                <th className="p-2">Status</th>
                <th className="p-2">Fetched</th>
                <th className="p-2">Upserted</th>
                <th className="p-2">Errors</th>
                <th className="p-2">Started</th>
              </tr>
            </thead>
            <tbody>
              {(syncRuns ?? []).map((r) => (
                <tr key={r.id} className="border-b">
                  <td className="p-2 font-medium">{r.source}</td>
                  <td className="p-2">
                    <Badge
                      variant={
                        r.status === "succeeded"
                          ? "default"
                          : r.status === "partial"
                            ? "secondary"
                            : "destructive"
                      }
                    >
                      {r.status}
                    </Badge>
                  </td>
                  <td className="p-2">{r.fetched}</td>
                  <td className="p-2">{r.upserted}</td>
                  <td className="p-2">{r.errors}</td>
                  <td className="p-2 text-muted-foreground">
                    {timeAgo(r.started_at)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

function TasksTab() {
  const qc = useQueryClient();
  const { data: tasks, isLoading } = useQuery({
    queryKey: ["admin", "tasks"],
    queryFn: () => api.get<AdminTask[]>("/admin/tasks", { status: "dead" }),
  });

  const requeue = useMutation({
    mutationFn: (id: string) => api.post(`/admin/tasks/${id}/requeue`),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["admin", "tasks"] });
      toast.success("Task requeued");
    },
  });

  if (isLoading) return <Skeleton className="h-64" />;

  if (!tasks?.length) {
    return (
      <div className="text-center py-8 text-muted-foreground">
        No dead tasks
      </div>
    );
  }

  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="border-b text-left">
            <th className="p-2">Kind</th>
            <th className="p-2">Status</th>
            <th className="p-2">Attempts</th>
            <th className="p-2">Error</th>
            <th className="p-2">Created</th>
            <th className="p-2">Action</th>
          </tr>
        </thead>
        <tbody>
          {tasks.map((t) => (
            <tr key={t.id} className="border-b">
              <td className="p-2 font-medium">{t.kind}</td>
              <td className="p-2">
                <Badge variant="destructive">{t.status}</Badge>
              </td>
              <td className="p-2">
                {t.attempts}/{t.max_attempts}
              </td>
              <td className="p-2 text-xs text-muted-foreground max-w-xs truncate">
                {t.error}
              </td>
              <td className="p-2 text-muted-foreground">
                {timeAgo(t.created_at)}
              </td>
              <td className="p-2">
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() => requeue.mutate(t.id)}
                >
                  <RefreshCw className="h-3 w-3 mr-1" />
                  Requeue
                </Button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function BudgetsTab() {
  const { data: budgets, isLoading } = useQuery({
    queryKey: ["admin", "budgets"],
    queryFn: () => api.get<Budget[]>("/admin/budgets"),
  });

  if (isLoading) return <Skeleton className="h-64" />;

  return (
    <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
      {(budgets ?? []).map((b) => {
        const pct = b.limit > 0 ? Math.min(100, (b.used / b.limit) * 100) : 0;
        return (
          <Card key={b.key}>
            <CardContent className="p-4 space-y-2">
              <div className="flex justify-between text-sm">
                <span className="font-medium">{b.key}</span>
                <span className="text-muted-foreground">
                  {b.used} / {b.limit} ({b.period})
                </span>
              </div>
              <Progress value={pct} />
            </CardContent>
          </Card>
        );
      })}
    </div>
  );
}

function AlertsTab() {
  const { data: alerts, isLoading } = useQuery({
    queryKey: ["admin", "alerts"],
    queryFn: () => api.get<AlertType[]>("/admin/alerts"),
  });

  if (isLoading) return <Skeleton className="h-64" />;

  if (!alerts?.length) {
    return (
      <div className="text-center py-8 text-muted-foreground">
        <CheckCircle className="h-8 w-8 mx-auto mb-2 text-green-500" />
        No alerts
      </div>
    );
  }

  return (
    <div className="space-y-3">
      {alerts.map((a, i) => (
        <Alert
          key={i}
          variant={a.level === "error" ? "destructive" : "default"}
        >
          {a.level === "error" ? (
            <XCircle className="h-4 w-4" />
          ) : (
            <AlertTriangle className="h-4 w-4" />
          )}
          <AlertDescription>
            <strong>{a.message}</strong>
            {a.detail && (
              <span className="block text-xs mt-1">{a.detail}</span>
            )}
          </AlertDescription>
        </Alert>
      ))}
    </div>
  );
}

export default function AdminPage() {
  return (
    <div className="p-4 md:p-6 space-y-4">
      <h1 className="text-2xl font-bold">Admin Dashboard</h1>
      <Tabs defaultValue="sources">
        <TabsList>
          <TabsTrigger value="sources">Sources</TabsTrigger>
          <TabsTrigger value="runs">Runs</TabsTrigger>
          <TabsTrigger value="tasks">Tasks</TabsTrigger>
          <TabsTrigger value="budgets">Budgets</TabsTrigger>
          <TabsTrigger value="alerts">Alerts</TabsTrigger>
        </TabsList>
        <TabsContent value="sources">
          <SourcesTab />
        </TabsContent>
        <TabsContent value="runs">
          <RunsTab />
        </TabsContent>
        <TabsContent value="tasks">
          <TasksTab />
        </TabsContent>
        <TabsContent value="budgets">
          <BudgetsTab />
        </TabsContent>
        <TabsContent value="alerts">
          <AlertsTab />
        </TabsContent>
      </Tabs>
    </div>
  );
}
