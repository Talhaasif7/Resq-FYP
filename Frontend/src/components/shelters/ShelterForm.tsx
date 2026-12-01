import { useState, type FormEvent } from "react";
import { Loader2, LocateFixed, Save } from "lucide-react";
import { useTranslation } from "@/contexts/LanguageContext";
import { api } from "@/lib/api";
import { shelterRecordSchema, type ShelterRecord } from "@/lib/contracts";
import { locate } from "@/lib/geolocation";

function payload(form: HTMLFormElement, withActive: boolean) {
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
    ...(withActive ? { active: data.get("active") === "on" } : {}),
  };
}

/**
 * Shelter details form. Administrators edit and list shelters directly; in
 * `register` mode a member submits a new shelter for verification instead.
 */
export default function ShelterForm({
  record,
  endpoint,
  register = false,
  onDone,
}: {
  record?: ShelterRecord;
  endpoint: string;
  register?: boolean;
  onDone: () => Promise<void> | void;
}) {
  const { t, isUrdu } = useTranslation();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [position, setPosition] = useState({
    latitude: record ? String(record.latitude) : "",
    longitude: record ? String(record.longitude) : "",
  });
  const id = record?.id ?? (register ? "register" : "new");
  const submit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    // React clears currentTarget once the handler yields, so keep the form.
    const form = event.currentTarget;
    setBusy(true);
    setError("");
    try {
      await api(endpoint, shelterRecordSchema, {
        method: "POST",
        body: JSON.stringify(payload(form, !register)),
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
        {!register && (
          <label className="checkbox-label">
            <input type="checkbox" name="active" defaultChecked={record?.active ?? true} />
            {t("shelterActive")}
          </label>
        )}
      </fieldset>
      {error && (
        <p role="alert" className="form-error">
          {error}
        </p>
      )}
      <div className="button-row">
        <button className="action primary" disabled={busy} type="submit">
          {busy ? <Loader2 size={17} className="animate-spin" /> : <Save size={17} />}
          {t(register ? "submitShelter" : "saveShelter")}
        </button>
      </div>
    </form>
  );
}
