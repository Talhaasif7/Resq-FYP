import { z } from "zod";

export const categorySchema = z.enum([
  "floods",
  "earthquakes",
  "security",
  "fire",
  "protest",
  "roadblock",
  "landslide",
  "smog",
  "heatwave",
  "other",
]);
export const CATEGORIES = categorySchema.options;
export const severitySchema = z.enum(["moderate", "high", "critical"]);
export const crisisSchema = z.object({
  id: z.string(),
  title: z.string(),
  titleUr: z.string(),
  description: z.string().default(""),
  descriptionUr: z.string().default(""),
  location: z.string(),
  locationUr: z.string(),
  category: categorySchema,
  severity: severitySchema,
  trustScore: z.number().int().min(0).max(100),
  verified: z.boolean(),
  createdAt: z.string().datetime({ offset: true }),
  latitude: z.number().min(-90).max(90),
  longitude: z.number().min(-180).max(180),
  source: z.enum(["community", "official", "demo"]),
  status: z.enum(["pending", "suspicious", "verified", "rejected"]),
  expiresAt: z.string().datetime({ offset: true }).nullable().optional(),
  hazardRadiusM: z.number().int().nullable().optional(),
  aiFlagged: z.boolean().optional(),
});
export type Crisis = z.infer<typeof crisisSchema>;
export type Category = z.infer<typeof categorySchema>;
export type Severity = z.infer<typeof severitySchema>;
const analysisItem = z.object({
  score: z.number().min(0).max(100),
  assessed: z.boolean().default(true),
});
export const verificationSchema = z.object({
  ai_trust_rating: z.number().min(0).max(100),
  tier: z.enum(["Flagged", "Needs Review", "Verified"]),
  should_broadcast: z.boolean(),
  mode: z.enum(["heuristic", "ml"]),
  analysis: z.object({
    linguistic: analysisItem,
    nlp: analysisItem,
    historical: analysisItem,
    consistency: analysisItem,
  }),
  flags: z.array(z.string()),
  recommendation: z.string(),
});
export type Verification = z.infer<typeof verificationSchema>;
export const reportResponseSchema = z.object({
  verification: verificationSchema,
  new_report: crisisSchema,
});
export const mediaViewSchema = z.object({
  id: z.string().uuid(),
  kind: z.enum(["image", "audio", "video"]),
  content_type: z.string(),
  size: z.number().int().positive(),
  language: z.enum(["en", "ur"]).nullable(),
  created_at: z.string().datetime({ offset: true }),
});
export const reportInputSchema = z.object({
  title: z.string().trim().min(5).max(160),
  description: z.string().trim().min(20).max(5000),
  description_ur: z.string().max(5000).optional(),
  category: categorySchema,
  severity: severitySchema,
  location: z.string().trim().min(2).max(200),
  latitude: z.number().min(23).max(37.5),
  longitude: z.number().min(60).max(78),
});
export const shelterSchema = z
  .object({
    id: z.string(),
    name: z.string(),
    nameUr: z.string(),
    city: z.string(),
    cityUr: z.string(),
    address: z.string(),
    latitude: z.number(),
    longitude: z.number(),
    capacity: z.number().positive(),
    occupancy: z.number().nonnegative(),
    phone: z.string().nullable(),
    updatedAt: z.string().datetime({ offset: true }),
    facilities: z.array(z.string()),
  })
  .refine((shelter) => shelter.occupancy <= shelter.capacity, "Occupancy exceeds capacity");
export type Shelter = z.infer<typeof shelterSchema>;
export const reviewCrisisSchema = crisisSchema.extend({
  reporterTrustScore: z.number().int().min(0).max(100),
  similarReports: z
    .array(
      z.object({
        id: z.string(),
        title: z.string(),
        status: z.string(),
        similarity: z.number().min(0).max(1),
        distanceKm: z.number().nonnegative(),
      }),
    )
    .default([]),
});
export const reputationSchema = z.object({
  trustScore: z.number().int().min(0).max(100),
  reportsSubmitted: z.number().int().nonnegative(),
  reportsVerified: z.number().int().nonnegative(),
  reportsRejected: z.number().int().nonnegative(),
  reviewsCompleted: z.number().int().nonnegative(),
  badgeLevel: z.number().int().min(0).max(3),
  badge: z.enum(["new", "bronze", "silver", "gold"]),
  nextBadgeAt: z.number().int().nullable(),
});
export type Reputation = z.infer<typeof reputationSchema>;
const sosStatusSchema = z.enum(["active", "acknowledged", "resolved", "cancelled"]);
export const sosSignalSchema = z.object({
  id: z.string(),
  status: sosStatusSchema,
  latitude: z.number(),
  longitude: z.number(),
  accuracy_m: z.number().nullable(),
  location_source: z.enum(["gps", "last_known"]),
  created_at: z.string().datetime({ offset: true }),
  updated_at: z.string().datetime({ offset: true }),
  acknowledged_at: z.string().datetime({ offset: true }).nullable(),
});
export type SOSSignal = z.infer<typeof sosSignalSchema>;
export const sosReceiptSchema = z.object({
  id: z.string(),
  status: sosStatusSchema,
  dispatched: z.literal(false),
  responders_alerted: z.number().int().nonnegative(),
  message: z.string(),
});
export const responderSosSchema = sosSignalSchema.extend({
  requester_name: z.string(),
  requester_phone: z.string().nullable(),
  requester_city: z.string().nullable(),
  acknowledged_by: z.string().nullable(),
});
export type ResponderSOS = z.infer<typeof responderSosSchema>;
export const nearbySheltersSchema = z.object({
  radiusKm: z.union([z.literal(20), z.literal(50), z.literal(100)]),
  expanded: z.boolean(),
  shelters: z.array(shelterSchema.and(z.object({ distanceKm: z.number().nonnegative() }))),
});
export type NearbyShelters = z.infer<typeof nearbySheltersSchema>;
export const shelterReviewSchema = z.object({
  status: z.enum(["pending", "verified", "rejected"]),
  submitted_by: z.string(),
  submitted_at: z.string(),
  reviewed_by: z.string().nullable(),
  reviewed_at: z.string().nullable(),
  note: z.string().nullable(),
});
export const shelterRecordSchema = shelterSchema.and(
  z.object({ active: z.boolean(), review: shelterReviewSchema.nullable().optional() }),
);
export const shelterSubmissionSchema = shelterRecordSchema.and(
  z.object({ submitted_by_name: z.string().nullable().optional() }),
);
export type ShelterSubmission = z.infer<typeof shelterSubmissionSchema>;
export type ShelterRecord = z.infer<typeof shelterRecordSchema>;
export const sessionSchema = z.object({
  access_token: z.string().min(1),
  expires_at: z.number().optional(),
  expires_in: z.number().optional(),
  user: z.object({
    id: z.string(),
    email: z.string().optional(),
    created_at: z.string(),
    user_metadata: z.record(z.string(), z.unknown()).default({}),
    app_metadata: z.record(z.string(), z.unknown()).default({}),
  }),
});
export type Session = z.infer<typeof sessionSchema>;

export const routeCoordinateSchema = z.object({
  latitude: z.number().finite().min(23).max(37.5),
  longitude: z.number().finite().min(60).max(78),
});
export type RouteCoordinate = z.infer<typeof routeCoordinateSchema>;
export const safeRouteInputSchema = z.object({
  origin: routeCoordinateSchema,
  destination: routeCoordinateSchema,
});
const positionSchema = z.tuple([
  z.number().finite().min(-180).max(180),
  z.number().finite().min(-90).max(90),
]);
const lineStringSchema = z.object({
  type: z.literal("LineString"),
  coordinates: z.array(positionSchema).min(2).max(100000),
});
// FR-09: the ordinary shortest route and the crises that block it.
export const directRouteSchema = z.object({
  route: lineStringSchema,
  distance_m: z.number().positive(),
  blocked: z.boolean(),
  blockers: z.array(
    z.object({
      id: z.string(),
      title: z.string(),
      title_ur: z.string(),
      category: z.string().nullable(),
      severity: z.string().nullable(),
      location: z.string().nullable(),
      location_ur: z.string().nullable(),
      radius_m: z.number(),
      latitude: z.number(),
      longitude: z.number(),
    }),
  ),
});
export type DirectRoute = z.infer<typeof directRouteSchema>;
export const safeRouteFoundSchema = z.object({
  status: z.literal("SAFE_ROUTE_FOUND"),
  message: z.string(),
  safe_route: z.object({
    type: z.literal("LineString"),
    coordinates: z.array(positionSchema).min(2).max(100000),
  }),
  hazards: z.object({
    type: z.literal("MultiPolygon"),
    coordinates: z.array(z.array(z.array(positionSchema))),
  }),
  distance_m: z.number().positive().max(50000),
  snapped_origin: positionSchema,
  snapped_destination: positionSchema,
  checked_at: z.string().datetime({ offset: true }),
  expires_at: z.string().datetime({ offset: true }),
  hazard_version: z.number().int().nonnegative(),
  graph_version: z.number().int().nonnegative(),
  network: z.string(),
  source: z.string(),
  direct: directRouteSchema.nullable().default(null),
});
export type SafeRouteFound = z.infer<typeof safeRouteFoundSchema>;
/** What the map draws: the checked safe route and/or the ordinary route. */
export type RouteView = { safe?: SafeRouteFound; direct?: DirectRoute };
export const routingCoverageSchema = z.object({
  areas: z.array(
    z.object({
      name: z.string(),
      bounds: z.tuple([z.number(), z.number(), z.number(), z.number()]),
      source: z.string(),
      imported_at: z.string().datetime({ offset: true }),
    }),
  ),
});
export const safeRouteResponseSchema = z.discriminatedUnion("status", [
  safeRouteFoundSchema,
  z.object({
    status: z.literal("NO_SAFE_ROUTE_FOUND"),
    message: z.string(),
    safe_route: z.null(),
    direct: directRouteSchema.nullable().default(null),
  }),
]);

export const accountSchema = z.object({
  user_id: z.string(),
  email: z.string(),
  full_name: z.string().default(""),
  city: z.string().default(""),
  phone: z.string().default(""),
  role: z.enum(["citizen", "volunteer"]),
  status: z.enum(["unsubmitted", "pending", "approved", "rejected"]),
  revision: z.number().int().nonnegative(),
  verification_status: z.enum(["unsubmitted", "pending", "verified", "rejected"]),
  decision_reason: z.string().nullable().default(null),
  reviewed_at: z.string().nullable().default(null),
  can_review_accounts: z.boolean(),
  is_admin: z.boolean(),
});
export type Account = z.infer<typeof accountSchema>;
export const accountReviewSchema = z.object({
  user_id: z.string(),
  email: z.string(),
  status: z.literal("pending"),
  revision: z.number().int().positive(),
  submitted_at: z.string(),
  application: z.object({
    full_name: z.string(),
    city: z.string(),
    phone: z.string(),
    role: z.enum(["citizen", "volunteer"]),
    cnic: z.string().nullable().optional(),
    coverage_area: z.string().nullable().optional(),
    reason: z.string().nullable().optional(),
  }),
});
export type AccountReview = z.infer<typeof accountReviewSchema>;
