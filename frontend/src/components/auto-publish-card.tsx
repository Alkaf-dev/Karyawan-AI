"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ShieldCheck } from "lucide-react";

import { useBusiness, useToast } from "@/components/providers";
import { Badge, Button, Card, CardHeader } from "@/components/ui";
import { patch } from "@/lib/api";
import type { Business } from "@/lib/types";
import { apiErrorMessage } from "@/lib/utils";

type Autonomy = { publishing_enabled?: boolean; publish_platforms?: string[] } & Record<string, unknown>;

/** Owner switch: let AI employees publish to YouTube without a per-video approval. */
export function AutoPublishCard({ platform = "youtube", label = "YouTube" }: { platform?: string; label?: string }) {
  const { business } = useBusiness();
  const queryClient = useQueryClient();
  const { toast } = useToast();
  const policy = (business?.policy ?? {}) as Record<string, unknown>;
  const autonomy = (policy.autonomy ?? {}) as Autonomy;
  const platforms = Array.isArray(autonomy.publish_platforms) ? autonomy.publish_platforms : [];
  const enabled = Boolean(autonomy.publishing_enabled) && platforms.includes(platform);

  const save = useMutation({
    mutationFn: (turnOn: boolean) => {
      const nextPlatforms = turnOn
        ? Array.from(new Set([...platforms, platform]))
        : platforms.filter((item) => item !== platform);
      const nextAutonomy: Autonomy = {
        ...autonomy,
        publish_platforms: nextPlatforms,
        publishing_enabled: nextPlatforms.length > 0,
      };
      return patch<Business>(`/businesses/${business?.id}`, { policy: { ...policy, autonomy: nextAutonomy } });
    },
    onSuccess: async (_, turnOn) => {
      await queryClient.invalidateQueries({ queryKey: ["businesses"] });
      toast({
        title: turnOn ? `Upload otomatis ${label} aktif` : `Upload otomatis ${label} dimatikan`,
        description: turnOn
          ? "Video yang selesai dibuat akan langsung diunggah tanpa menunggu persetujuan."
          : "Setiap unggahan kembali menunggu persetujuan Anda di menu Approvals.",
        tone: "success",
      });
    },
    onError: (error) => toast({ title: "Gagal menyimpan", description: apiErrorMessage(error), tone: "error" }),
  });

  if (!business) return null;
  return (
    <Card>
      <CardHeader
        title={
          <span className="flex items-center gap-2">
            <ShieldCheck className="size-4" /> Upload otomatis ke {label}
            <Badge tone={enabled ? "success" : "neutral"}>{enabled ? "Aktif" : "Mati"}</Badge>
          </span>
        }
        description={
          enabled
            ? `Karyawan AI langsung mengunggah video ke ${label} tanpa meminta persetujuan per video. Platform lain tetap perlu persetujuan.`
            : `Saat ini setiap unggahan ke ${label} menunggu persetujuan Anda di menu Approvals. Nyalakan agar video langsung diunggah otomatis.`
        }
        action={
          <Button
            variant={enabled ? "secondary" : "primary"}
            size="sm"
            loading={save.isPending}
            onClick={() => {
              if (!enabled && !window.confirm(`Izinkan Karyawan AI mengunggah ke ${label} tanpa persetujuan per video?`)) return;
              save.mutate(!enabled);
            }}
          >
            {enabled ? "Matikan" : "Nyalakan"}
          </Button>
        }
      />
      <div className="p-5 pt-3" />
    </Card>
  );
}
