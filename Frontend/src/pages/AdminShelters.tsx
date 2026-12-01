import { useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, Loader2, Pencil, Plus, Save, X } from "lucide-react";
import { z } from "zod";
import AppShell from "@/components/layout/AppShell";
import PageIntro from "@/components/layout/PageIntro";
import StateCard from "@/components/layout/StateCard";
import Reveal from "@/components/motion/Reveal";
import { useTranslation } from "@/contexts/LanguageContext";
import { api } from "@/lib/api";
import { shelterRecordSchema, type ShelterRecord } from "@/lib/contracts";
import ShelterForm from "@/components/shelters/ShelterForm";
import ShelterReviewQueue from "@/components/shelters/ShelterReviewQueue";

const ADMIN_SHELTERS = "/api/v1/admin/shelters";

function OccupancyControl({
  record,
  onDone,
}: {
  record: ShelterRecord;
  onDone: () => Promise<void>;
}) {
  const { t } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const occupancy = Number(new FormData(event.currentTarget).get("occupancy"));
    setBusy(true);
    setError(false);
    try {
      await api(`${ADMIN_SHELTERS}/${record.id}/occupancy`, shelterRecordSchema, {
        method: "POST",
        body: JSON.stringify({ occupancy }),
      });
      await onDone();
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  };
  return (
    <form className="button-row" onSubmit={(event) => void submit(event)}>
      <label htmlFor={`occupancy-${record.id}`} className="sr-only">
        {t("occupancy")}
      </label>
      <input
        id={`occupancy-${record.id}`}
        name="occupancy"
        type="number"
        min={0}
        max={record.capacity}
        defaultValue={record.occupancy}
        required
        dir="ltr"
      />
      <button className="action secondary" disabled={busy} type="submit">
        {busy ? <Loader2 size={16} className="animate-spin" /> : <Save size={16} />}
        {t("updateOccupancy")}
      </button>
      {error && (
        <span role="alert" className="form-error">
          {t("requestFailed")}
        </span>
      )}
    </form>
  );
}

export default function AdminShelters() {
  const { t, isUrdu } = useTranslation();
  const client = useQueryClient();
  const [editing, setEditing] = useState<string>();
  const [adding, setAdding] = useState(false);
  const [saved, setSaved] = useState(false);
  const records = useQuery({
    queryKey: ["admin-shelters"],
    queryFn: ({ signal }) => api(ADMIN_SHELTERS, z.array(shelterRecordSchema), { signal }),
    retry: false,
    gcTime: 0,
  });
  const refresh = async () => {
    setEditing(undefined);
    setAdding(false);
    setSaved(true);
    await Promise.all([
      client.invalidateQueries({ queryKey: ["admin-shelters"] }),
      client.invalidateQueries({ queryKey: ["shelters"] }),
    ]);
  };
  return (
    <AppShell>
      <PageIntro
        eyebrow={t("shelters")}
        title={t("manageShelters")}
        description={t("manageSheltersSubtitle")}
        icon={Building2}
        action={
          <button
            className="action primary"
            onClick={() => {
              setAdding((value) => !value);
              setSaved(false);
            }}
          >
            {adding ? <X size={18} /> : <Plus size={18} />}
            {adding ? t("cancelEdit") : t("addShelter")}
          </button>
        }
      />
      {saved && (
        <p className="notice" role="status">
          {t("shelterSaved")}
        </p>
      )}
      {adding && (
        <Reveal className="panel">
          <h2>{t("addShelter")}</h2>
          <ShelterForm endpoint={ADMIN_SHELTERS} onDone={refresh} />
        </Reveal>
      )}
      {records.isPending ? (
        <div className="panel shimmer h-48" role="status" aria-label={t("connecting")} />
      ) : records.isError ? (
        <StateCard icon={Building2} title={t("requestFailed")}>
          <button className="action secondary" onClick={() => void records.refetch()}>
            {t("retry")}
          </button>
        </StateCard>
      ) : !records.data.length ? (
        <StateCard icon={Building2} title={t("noShelterRecords")} />
      ) : (
        <div className="shelter-grid">
          {records.data.map((record) => (
            <Reveal as="article" className="panel shelter-card" key={record.id}>
              <div className="shelter-card-top">
                <h3>{isUrdu ? record.nameUr : record.name}</h3>
                <span className={`status-badge ${record.active ? "success" : "warning"}`}>
                  {record.active ? t("open") : t("closedShelter")}
                </span>
              </div>
              <p className="field-note">
                {isUrdu ? record.cityUr : record.city} · {record.occupancy} / {record.capacity}
              </p>
              {editing === record.id ? (
                <>
                  <ShelterForm
                    record={record}
                    endpoint={`${ADMIN_SHELTERS}/${record.id}`}
                    onDone={refresh}
                  />
                  <button className="action secondary" onClick={() => setEditing(undefined)}>
                    <X size={16} />
                    {t("cancelEdit")}
                  </button>
                </>
              ) : (
                <>
                  <OccupancyControl record={record} onDone={refresh} />
                  <button
                    className="action secondary"
                    onClick={() => {
                      setEditing(record.id);
                      setSaved(false);
                    }}
                  >
                    <Pencil size={16} />
                    {t("editShelter")}
                  </button>
                </>
              )}
            </Reveal>
          ))}
        </div>
      )}
      <ShelterReviewQueue />
    </AppShell>
  );
}
