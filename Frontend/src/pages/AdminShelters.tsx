import { useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, Loader2, LocateFixed, Pencil, Plus, Save, X } from "lucide-react";
import { z } from "zod";
import AppShell from "@/components/layout/AppShell";
import PageIntro from "@/components/layout/PageIntro";
import StateCard from "@/components/layout/StateCard";
import Reveal from "@/components/motion/Reveal";
import { useTranslation } from "@/contexts/LanguageContext";
import { api } from "@/lib/api";
import { shelterRecordSchema, type ShelterRecord } from "@/lib/contracts";
import { locate } from "@/lib/geolocation";

const ADMIN_SHELTERS = "/api/v1/admin/shelters";

function payload(form: HTMLFormElement) {
  const data = new FormData(form);
  const text = (name: string) => String(data.get(name) || "").trim();
  return {
    name: text("name"),
    nameUr: text("nameUr"),
    city: text("city"),
    cityUr: text("cityUr"),
    address: text("address"),
    latitude: Number(text("latitude")),
    longitude: Number(text("longitude")),
    capacity: Number(text("capacity")),
    occupancy: Number(text("occupancy")),
    phone: text("phone") || null,
    facilities: text("facilities")
      .split(",")
      .map((item) => item.trim())
      .filter(Boolean),
    active: data.get("active") === "on",
  };
}

function ShelterForm({ record, onDone }: { record?: ShelterRecord; onDone: () => Promise<void> }) {
  const { t, isUrdu } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [position, setPosition] = useState({
    latitude: record ? String(record.latitude) : "",
    longitude: record ? String(record.longitude) : "",
  });
  const id = record?.id ?? "new";
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    // React clears currentTarget once the handler yields, so keep the form.
    const form = event.currentTarget;
    setBusy(true);
    setError("");
    try {
      await api(record ? `${ADMIN_SHELTERS}/${record.id}` : ADMIN_SHELTERS, shelterRecordSchema, {
        method: "POST",
        body: JSON.stringify(payload(form)),
      });
      if (!record) form.reset();
      await onDone();
    } catch (failure: unknown) {
      setError(
        isUrdu
          ? t("requestFailed")
          : failure instanceof Error
            ? failure.message
            : t("requestFailed"),
      );
    } finally {
      setBusy(false);
    }
  };
  const field = (name: string, label: Parameters<typeof t>[0], props: object = {}) => (
    <label htmlFor={`${id}-${name}`}>
      {t(label)}
      <input id={`${id}-${name}`} name={name} required {...props} />
    </label>
  );
  return (
    <form className="account-form" onSubmit={(event) => void submit(event)} aria-busy={busy}>
      <fieldset disabled={busy}>
        <div className="form-grid">
          {field("name", "shelterNameEn", {
            defaultValue: record?.name,
            minLength: 3,
            maxLength: 120,
          })}
          {field("nameUr", "shelterNameUr", {
            defaultValue: record?.nameUr,
            dir: "rtl",
            lang: "ur",
            minLength: 2,
            maxLength: 120,
          })}
          {field("city", "cityEn", { defaultValue: record?.city, minLength: 2, maxLength: 80 })}
          {field("cityUr", "cityUr", {
            defaultValue: record?.cityUr,
            dir: "rtl",
            lang: "ur",
            minLength: 2,
            maxLength: 80,
          })}
        </div>
        {field("address", "address", {
          defaultValue: record?.address,
          minLength: 5,
          maxLength: 240,
        })}
        <div className="form-grid">
          {field("latitude", "latitude", {
            type: "number",
            step: "any",
            min: 23,
            max: 37.5,
            dir: "ltr",
            value: position.latitude,
            onChange: (event: React.ChangeEvent<HTMLInputElement>) =>
              setPosition((current) => ({ ...current, latitude: event.target.value })),
          })}
          {field("longitude", "longitude", {
            type: "number",
            step: "any",
            min: 60,
            max: 78,
            dir: "ltr",
            value: position.longitude,
            onChange: (event: React.ChangeEvent<HTMLInputElement>) =>
              setPosition((current) => ({ ...current, longitude: event.target.value })),
          })}
        </div>
        <button
          type="button"
          className="action secondary"
          onClick={() =>
            void locate()
              .then((coords) =>
                setPosition({
                  latitude: coords.latitude.toFixed(6),
                  longitude: coords.longitude.toFixed(6),
                }),
              )
              .catch(() => setError(t("locationForShelters")))
          }
        >
          <LocateFixed size={16} />
          {t("useMyLocation")}
        </button>
        <div className="form-grid">
          {field("capacity", "capacity", {
            type: "number",
            min: 1,
            max: 100000,
            defaultValue: record?.capacity,
          })}
          {field("occupancy", "occupancy", {
            type: "number",
            min: 0,
            max: 100000,
            defaultValue: record?.occupancy ?? 0,
          })}
        </div>
        <label htmlFor={`${id}-phone`}>
          {t("verifiedPhone")}
          <input
            id={`${id}-phone`}
            name="phone"
            type="tel"
            dir="ltr"
            maxLength={20}
            pattern="\+?[0-9][0-9 \-]{2,18}"
            defaultValue={record?.phone ?? ""}
          />
        </label>
        <label htmlFor={`${id}-facilities`}>
          {t("facilitiesList")}
          <input
            id={`${id}-facilities`}
            name="facilities"
            maxLength={500}
            defaultValue={record?.facilities.join(", ")}
          />
        </label>
        <label className="checkbox-label">
          <input type="checkbox" name="active" defaultChecked={record?.active ?? true} />
          {t("shelterActive")}
        </label>
      </fieldset>
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      <div className="button-row">
        <button className="action primary" disabled={busy} type="submit">
          {busy ? <Loader2 size={17} className="animate-spin" /> : <Save size={17} />}
          {t("saveShelter")}
        </button>
      </div>
    </form>
  );
}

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
          <ShelterForm onDone={refresh} />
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
                  <ShelterForm record={record} onDone={refresh} />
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
    </AppShell>
  );
}
