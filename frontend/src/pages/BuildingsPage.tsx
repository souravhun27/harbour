import { useEffect, useState, type FormEvent } from "react";
import { Building2, ChevronRight, Layers, MapPin, Plus, RefreshCw, Wrench } from "lucide-react";
import type { Navigate } from "../App";
import { useAuth } from "../auth/AuthContext";
import {
  ApiError,
  createBlock,
  createBuilding,
  createFloor,
  getBuildingTree,
  listBuildings,
  updateBuilding,
} from "../lib/api";
import type {
  BuildingSummary,
  BuildingTree,
  MembershipRole,
} from "../types/api";

export function BuildingsPage({
  organizationId,
  role,
  initialBuildingId,
  navigate,
}: {
  organizationId: number;
  role: MembershipRole;
  initialBuildingId?: number | null;
  navigate: Navigate;
}) {
  const { getAccessToken, invalidateSession } = useAuth();
  const isManager = role === "MANAGER";

  // List view state
  const [buildings, setBuildings] = useState<BuildingSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [successNotice, setSuccessNotice] = useState("");
  const [reloadTick, setReloadTick] = useState(0);

  // Selected building for Tree / Detail view
  const [selectedBuildingId, setSelectedBuildingId] = useState<number | null>(
    initialBuildingId ?? null,
  );
  const [tree, setTree] = useState<BuildingTree | null>(null);
  const [treeLoading, setTreeLoading] = useState(false);
  const [treeError, setTreeError] = useState("");

  // Create Building Modal / Form state
  const [showAddBuilding, setShowAddBuilding] = useState(false);
  const [bName, setBName] = useState("");
  const [bCode, setBCode] = useState("");
  const [bAddress, setBAddress] = useState("");
  const [bDesc, setBDesc] = useState("");
  const [bSubmitting, setBSubmitting] = useState(false);
  const [bError, setBError] = useState("");

  // Create Block Form state
  const [showAddBlock, setShowAddBlock] = useState(false);
  const [blkName, setBlkName] = useState("");
  const [blkCode, setBlkCode] = useState("");
  const [blkDesc, setBlkDesc] = useState("");
  const [blkSubmitting, setBlkSubmitting] = useState(false);
  const [blkError, setBlkError] = useState("");

  // Create Floor Form state
  const [showAddFloor, setShowAddFloor] = useState(false);
  const [flrNumber, setFlrNumber] = useState("");
  const [flrLabel, setFlrLabel] = useState("");
  const [flrBlockId, setFlrBlockId] = useState<string>("");
  const [flrSubmitting, setFlrSubmitting] = useState(false);
  const [flrError, setFlrError] = useState("");

  // Fetch buildings list
  useEffect(() => {
    const controller = new AbortController();
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return () => controller.abort();
    }
    setLoading(true);
    setError("");

    listBuildings(organizationId, token, controller.signal)
      .then((items) => {
        if (!controller.signal.aborted) {
          setBuildings(items);
          setLoading(false);
        }
      })
      .catch((err: unknown) => {
        if (!controller.signal.aborted) {
          if (err instanceof ApiError && err.status === 401) {
            invalidateSession();
            return;
          }
          setError(
            err instanceof Error
              ? err.message
              : "Failed to load buildings list.",
          );
          setLoading(false);
        }
      });

    return () => controller.abort();
  }, [getAccessToken, invalidateSession, organizationId, reloadTick]);

  // Fetch building tree when a building is selected
  useEffect(() => {
    if (!selectedBuildingId) {
      setTree(null);
      return;
    }
    const controller = new AbortController();
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return () => controller.abort();
    }
    setTreeLoading(true);
    setTreeError("");

    getBuildingTree(organizationId, selectedBuildingId, token, controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) {
          setTree(data);
          setTreeLoading(false);
        }
      })
      .catch((err: unknown) => {
        if (!controller.signal.aborted) {
          if (err instanceof ApiError && err.status === 401) {
            invalidateSession();
            return;
          }
          setTreeError(
            err instanceof Error
              ? err.message
              : "Failed to load building hierarchy tree.",
          );
          setTreeLoading(false);
        }
      });

    return () => controller.abort();
  }, [getAccessToken, invalidateSession, organizationId, selectedBuildingId, reloadTick]);

  async function handleCreateBuilding(e: FormEvent) {
    e.preventDefault();
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return;
    }
    if (!bName.trim()) {
      setBError("Building name is required");
      return;
    }
    setBSubmitting(true);
    setBError("");
    try {
      await createBuilding(
        organizationId,
        {
          name: bName.trim(),
          code: bCode.trim() || undefined,
          address: bAddress.trim() || undefined,
          description: bDesc.trim() || undefined,
        },
        token,
      );
      setSuccessNotice(`Building "${bName.trim()}" created successfully.`);
      setShowAddBuilding(false);
      setBName("");
      setBCode("");
      setBAddress("");
      setBDesc("");
      setReloadTick((v) => v + 1);
    } catch (err: unknown) {
      setBError(
        err instanceof Error
          ? err.message
          : "Failed to create building. Please check the fields.",
      );
    } finally {
      setBSubmitting(false);
    }
  }

  async function handleToggleActive(building: BuildingSummary) {
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return;
    }
    try {
      await updateBuilding(
        organizationId,
        building.id,
        { is_active: !building.is_active },
        token,
      );
      setSuccessNotice(
        `Building "${building.name}" ${building.is_active ? "deactivated" : "reactivated"}.`,
      );
      setReloadTick((v) => v + 1);
    } catch (err: unknown) {
      setError(err instanceof Error ? err.message : "Failed to update status.");
    }
  }

  async function handleCreateBlock(e: FormEvent) {
    e.preventDefault();
    if (!selectedBuildingId) return;
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return;
    }
    if (!blkName.trim()) {
      setBlkError("Block name is required");
      return;
    }
    setBlkSubmitting(true);
    setBlkError("");
    try {
      await createBlock(
        organizationId,
        selectedBuildingId,
        {
          name: blkName.trim(),
          code: blkCode.trim() || undefined,
          description: blkDesc.trim() || undefined,
        },
        token,
      );
      setSuccessNotice(`Block "${blkName.trim()}" created successfully.`);
      setShowAddBlock(false);
      setBlkName("");
      setBlkCode("");
      setBlkDesc("");
      setReloadTick((v) => v + 1);
    } catch (err: unknown) {
      setBlkError(
        err instanceof Error ? err.message : "Failed to create block.",
      );
    } finally {
      setBlkSubmitting(false);
    }
  }

  async function handleCreateFloor(e: FormEvent) {
    e.preventDefault();
    if (!selectedBuildingId) return;
    const token = getAccessToken();
    if (!token) {
      invalidateSession();
      return;
    }
    const num = parseInt(flrNumber, 10);
    if (isNaN(num)) {
      setFlrError("Valid floor number is required (e.g. 0, 1, 2 or -1 for basement)");
      return;
    }
    setFlrSubmitting(true);
    setFlrError("");
    try {
      await createFloor(
        organizationId,
        selectedBuildingId,
        {
          floor_number: num,
          floor_label: flrLabel.trim() || undefined,
          block_id: flrBlockId ? parseInt(flrBlockId, 10) : undefined,
        },
        token,
      );
      setSuccessNotice(`Floor ${num} created successfully.`);
      setShowAddFloor(false);
      setFlrNumber("");
      setFlrLabel("");
      setFlrBlockId("");
      setReloadTick((v) => v + 1);
    } catch (err: unknown) {
      setFlrError(
        err instanceof Error ? err.message : "Failed to create floor.",
      );
    } finally {
      setFlrSubmitting(false);
    }
  }

  // ── Render Tree View ──────────────────────────────────────────────────────────
  if (selectedBuildingId) {
    return (
      <section className="account-page dashboard-account-page" aria-labelledby="building-tree-title">
        <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "1rem" }}>
          <div>
            <button
              type="button"
              className="button"
              onClick={() => {
                setSelectedBuildingId(null);
                navigate("/app/buildings");
              }}
              style={{ marginBottom: "0.5rem" }}
            >
              ← Back to all buildings
            </button>
            <h1 id="building-tree-title">
              {tree ? tree.building.name : "Building Structure"}
            </h1>
          </div>
          {isManager && (
            <div style={{ display: "flex", gap: "0.5rem" }}>
              <button
                type="button"
                className="button button-primary"
                onClick={() => {
                  setShowAddBlock(true);
                  setShowAddFloor(false);
                }}
              >
                <Plus size={15} aria-hidden="true" /> Add Block
              </button>
              <button
                type="button"
                className="button button-primary"
                onClick={() => {
                  setShowAddFloor(true);
                  setShowAddBlock(false);
                }}
              >
                <Plus size={15} aria-hidden="true" /> Add Floor
              </button>
            </div>
          )}
        </div>

        {successNotice && (
          <div className="notice-banner" role="status" style={{ marginBottom: "1rem" }}>
            {successNotice}
          </div>
        )}

        {treeError && <p className="form-alert" role="alert">{treeError}</p>}
        {treeLoading && (
          <div className="dashboard-shell-state" role="status">
            <span className="shell-state-mark" aria-hidden="true"><RefreshCw size={18} /></span>
            <p>Loading hierarchy tree…</p>
          </div>
        )}

        {/* Add Block Form */}
        {showAddBlock && (
          <div className="auth-card" style={{ maxWidth: "600px", marginBottom: "1.5rem" }}>
            <h3>Add New Block / Wing</h3>
            <form onSubmit={handleCreateBlock}>
              {blkError && <p className="form-alert" role="alert">{blkError}</p>}
              <label className="form-field">
                <span>Block Name *</span>
                <input
                  type="text"
                  required
                  placeholder="e.g. North Wing, Block B"
                  value={blkName}
                  onChange={(e) => setBlkName(e.target.value)}
                />
              </label>
              <label className="form-field">
                <span>Code (optional)</span>
                <input
                  type="text"
                  placeholder="e.g. BLK-B"
                  value={blkCode}
                  onChange={(e) => setBlkCode(e.target.value)}
                />
              </label>
              <label className="form-field">
                <span>Description (optional)</span>
                <textarea
                  rows={2}
                  placeholder="Notes about this block"
                  value={blkDesc}
                  onChange={(e) => setBlkDesc(e.target.value)}
                />
              </label>
              <div style={{ display: "flex", gap: "0.5rem", marginTop: "1rem" }}>
                <button type="submit" className="button button-primary" disabled={blkSubmitting}>
                  {blkSubmitting ? "Creating…" : "Save Block"}
                </button>
                <button
                  type="button"
                  className="button"
                  onClick={() => setShowAddBlock(false)}
                >
                  Cancel
                </button>
              </div>
            </form>
          </div>
        )}

        {/* Add Floor Form */}
        {showAddFloor && (
          <div className="auth-card" style={{ maxWidth: "600px", marginBottom: "1.5rem" }}>
            <h3>Add New Floor</h3>
            <form onSubmit={handleCreateFloor}>
              {flrError && <p className="form-alert" role="alert">{flrError}</p>}
              <label className="form-field">
                <span>Floor Number *</span>
                <input
                  type="number"
                  required
                  placeholder="e.g. 0 for ground, 1 for first, -1 for basement"
                  value={flrNumber}
                  onChange={(e) => setFlrNumber(e.target.value)}
                />
              </label>
              <label className="form-field">
                <span>Display Label (optional)</span>
                <input
                  type="text"
                  placeholder="e.g. Ground Floor, Level 1"
                  value={flrLabel}
                  onChange={(e) => setFlrLabel(e.target.value)}
                />
              </label>
              {tree && tree.blocks.length > 0 && (
                <label className="form-field">
                  <span>Parent Block (optional)</span>
                  <select
                    value={flrBlockId}
                    onChange={(e) => setFlrBlockId(e.target.value)}
                  >
                    <option value="">None (Whole building floor)</option>
                    {tree.blocks.map((b) => (
                      <option key={b.block.id} value={b.block.id}>
                        {b.block.name} {b.block.code ? `(${b.block.code})` : ""}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <div style={{ display: "flex", gap: "0.5rem", marginTop: "1rem" }}>
                <button type="submit" className="button button-primary" disabled={flrSubmitting}>
                  {flrSubmitting ? "Creating…" : "Save Floor"}
                </button>
                <button
                  type="button"
                  className="button"
                  onClick={() => setShowAddFloor(false)}
                >
                  Cancel
                </button>
              </div>
            </form>
          </div>
        )}

        {tree && (
          <div className="building-tree-content">
            {/* Building Info Card */}
            <div className="account-details" style={{ marginBottom: "1.5rem" }}>
              <div><span>BUILDING CODE</span><strong>{tree.building.code || "None"}</strong></div>
              <div><span>ADDRESS</span><strong>{tree.building.address || "Unspecified"}</strong></div>
              <div><span>STATUS</span><strong>{tree.building.is_active ? "Active" : "Inactive"}</strong></div>
              <div>
                <span>HIERARCHY SUMMARY</span>
                <strong>
                  {tree.blocks.length} block(s), {tree.floors.length} main floor(s)
                </strong>
              </div>
            </div>

            {/* Blocks Section */}
            {tree.blocks.length > 0 && (
              <div style={{ marginBottom: "2rem" }}>
                <h2 style={{ fontSize: "1.15rem", marginBottom: "0.75rem" }}>Blocks & Wings</h2>
                {tree.blocks.map((bNode) => (
                  <div
                    key={bNode.block.id}
                    style={{
                      border: "1px solid var(--border)",
                      borderRadius: "8px",
                      padding: "1rem",
                      marginBottom: "1rem",
                      backgroundColor: "var(--surface-2)",
                    }}
                  >
                    <div style={{ display: "flex", alignItems: "center", gap: "0.5rem", marginBottom: "0.5rem" }}>
                      <Building2 size={16} />
                      <strong style={{ fontSize: "1.05rem" }}>{bNode.block.name}</strong>
                      {bNode.block.code && (
                        <span className="members-badge">{bNode.block.code}</span>
                      )}
                    </div>
                    {bNode.block.description && (
                      <p style={{ margin: "0.25rem 0 0.75rem", color: "var(--text-3)" }}>
                        {bNode.block.description}
                      </p>
                    )}

                    {/* Floors in this Block */}
                    {bNode.floors.length === 0 && (
                      <p style={{ fontStyle: "italic", color: "var(--text-3)" }}>
                        No floors added to this block yet.
                      </p>
                    )}
                    {bNode.floors.map((fNode) => (
                      <div
                        key={fNode.floor.id}
                        style={{
                          marginLeft: "1rem",
                          padding: "0.75rem",
                          borderLeft: "2px solid var(--accent)",
                          marginBottom: "0.5rem",
                        }}
                      >
                        <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
                          <Layers size={14} />
                          <strong>
                            {fNode.floor.floor_label || `Floor ${fNode.floor.floor_number}`}
                          </strong>
                          <span style={{ fontSize: "0.8rem", color: "var(--text-3)" }}>
                            (Level {fNode.floor.floor_number})
                          </span>
                        </div>

                        {/* Rooms in this floor */}
                        <div style={{ marginTop: "0.5rem" }}>
                          {fNode.rooms.length === 0 ? (
                            <span style={{ fontSize: "0.85rem", color: "var(--text-3)" }}>
                              No spaces assigned to this floor.
                            </span>
                          ) : (
                            <ul style={{ listStyle: "none", padding: 0, margin: "0.25rem 0" }}>
                              {fNode.rooms.map((rm) => (
                                <li
                                  key={rm.id}
                                  style={{
                                    display: "flex",
                                    alignItems: "center",
                                    gap: "0.5rem",
                                    fontSize: "0.875rem",
                                    padding: "0.25rem 0",
                                  }}
                                >
                                  <ChevronRight size={12} />
                                  <strong>{rm.name}</strong>
                                  <span style={{ color: "var(--text-3)", fontSize: "0.8rem" }}>
                                    Path: {tree.building.name} → {bNode.block.name} →{" "}
                                    {fNode.floor.floor_label || `Floor ${fNode.floor.floor_number}`} → {rm.name}
                                  </span>
                                  <span className="members-badge">{rm.room_type}</span>
                                  {navigate && (
                                    <button
                                      type="button"
                                      className="button"
                                      onClick={() => navigate(`/app/rooms/${rm.id}`)}
                                      style={{
                                        marginLeft: "auto",
                                        padding: "0.2rem 0.5rem",
                                        fontSize: "0.75rem",
                                        display: "inline-flex",
                                        alignItems: "center",
                                        gap: "0.3rem",
                                      }}
                                      title="Open room on-call and complaints"
                                    >
                                      <Wrench size={12} /> On-Call
                                    </button>
                                  )}
                                </li>
                              ))}
                            </ul>
                          )}
                        </div>
                      </div>
                    ))}
                  </div>
                ))}
              </div>
            )}

            {/* Direct Floors (not under a block) */}
            <div>
              <h2 style={{ fontSize: "1.15rem", marginBottom: "0.75rem" }}>
                {tree.blocks.length > 0 ? "Main / Independent Floors" : "Floors"}
              </h2>
              {tree.floors.length === 0 ? (
                <p style={{ fontStyle: "italic", color: "var(--text-3)" }}>
                  No standalone floors configured.
                </p>
              ) : (
                tree.floors.map((fNode) => (
                  <div
                    key={fNode.floor.id}
                    style={{
                      border: "1px solid var(--border)",
                      borderRadius: "6px",
                      padding: "0.75rem 1rem",
                      marginBottom: "0.75rem",
                    }}
                  >
                    <div style={{ display: "flex", alignItems: "center", gap: "0.5rem" }}>
                      <Layers size={15} />
                      <strong>
                        {fNode.floor.floor_label || `Floor ${fNode.floor.floor_number}`}
                      </strong>
                      <span style={{ fontSize: "0.85rem", color: "var(--text-3)" }}>
                        (Level {fNode.floor.floor_number})
                      </span>
                    </div>

                    {/* Rooms */}
                    <div style={{ marginTop: "0.5rem" }}>
                      {fNode.rooms.length === 0 ? (
                        <span style={{ fontSize: "0.85rem", color: "var(--text-3)" }}>
                          No rooms on this floor.
                        </span>
                      ) : (
                        <ul style={{ listStyle: "none", padding: 0, margin: "0.25rem 0" }}>
                          {fNode.rooms.map((rm) => (
                            <li
                              key={rm.id}
                              style={{
                                display: "flex",
                                alignItems: "center",
                                gap: "0.5rem",
                                fontSize: "0.875rem",
                                padding: "0.25rem 0",
                              }}
                            >
                              <ChevronRight size={12} />
                              <strong>{rm.name}</strong>
                              <span style={{ color: "var(--text-3)", fontSize: "0.8rem" }}>
                                Path: {tree.building.name} →{" "}
                                {fNode.floor.floor_label || `Floor ${fNode.floor.floor_number}`} → {rm.name}
                              </span>
                              <span className="members-badge">{rm.room_type}</span>
                              {navigate && (
                                <button
                                  type="button"
                                  className="button"
                                  onClick={() => navigate(`/app/rooms/${rm.id}`)}
                                  style={{
                                    marginLeft: "auto",
                                    padding: "0.2rem 0.5rem",
                                    fontSize: "0.75rem",
                                    display: "inline-flex",
                                    alignItems: "center",
                                    gap: "0.3rem",
                                  }}
                                  title="Open room on-call and complaints"
                                >
                                  <Wrench size={12} /> On-Call
                                </button>
                              )}
                            </li>
                          ))}
                        </ul>
                      )}
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        )}
      </section>
    );
  }

  // ── Render List View ──────────────────────────────────────────────────────────
  return (
    <section className="account-page dashboard-account-page" aria-labelledby="buildings-list-title">
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: "1rem" }}>
        <div>
          <p className="section-overline">PHYSICAL SPACES</p>
          <h1 id="buildings-list-title">Building Management</h1>
          <p className="account-lede">
            View and manage buildings, wings, floors, and room hierarchies.
          </p>
        </div>
        {isManager && (
          <button
            type="button"
            className="button button-primary"
            onClick={() => setShowAddBuilding(true)}
          >
            <Plus size={15} aria-hidden="true" /> Add Building
          </button>
        )}
      </div>

      {successNotice && (
        <div className="notice-banner" role="status" style={{ marginBottom: "1rem" }}>
          {successNotice}
        </div>
      )}

      {error && <p className="form-alert" role="alert">{error}</p>}

      {/* Add Building Modal/Form */}
      {showAddBuilding && (
        <div className="auth-card" style={{ maxWidth: "600px", marginBottom: "1.5rem" }}>
          <h2>Add New Building</h2>
          <form onSubmit={handleCreateBuilding}>
            {bError && <p className="form-alert" role="alert">{bError}</p>}
            <label className="form-field">
              <span>Building Name *</span>
              <input
                type="text"
                required
                placeholder="e.g. Tower Alpha, Central Hall"
                value={bName}
                onChange={(e) => setBName(e.target.value)}
              />
            </label>
            <label className="form-field">
              <span>Building Code (optional)</span>
              <input
                type="text"
                placeholder="e.g. BLD-A"
                value={bCode}
                onChange={(e) => setBCode(e.target.value)}
              />
            </label>
            <label className="form-field">
              <span>Address / Descriptive Location (optional)</span>
              <input
                type="text"
                placeholder="e.g. West Campus, Gate 4"
                value={bAddress}
                onChange={(e) => setBAddress(e.target.value)}
              />
            </label>
            <label className="form-field">
              <span>Description (optional)</span>
              <textarea
                rows={2}
                placeholder="Facility purpose, access notes"
                value={bDesc}
                onChange={(e) => setBDesc(e.target.value)}
              />
            </label>
            <div style={{ display: "flex", gap: "0.5rem", marginTop: "1rem" }}>
              <button type="submit" className="button button-primary" disabled={bSubmitting}>
                {bSubmitting ? "Creating…" : "Save Building"}
              </button>
              <button
                type="button"
                className="button"
                onClick={() => setShowAddBuilding(false)}
              >
                Cancel
              </button>
            </div>
          </form>
        </div>
      )}

      {loading && (
        <div className="dashboard-shell-state" role="status">
          <span className="shell-state-mark" aria-hidden="true"><RefreshCw size={18} /></span>
          <p>Loading buildings…</p>
        </div>
      )}

      {!loading && buildings.length === 0 && (
        <div className="dashboard-access-denied" role="status" style={{ textAlign: "center", padding: "2.5rem" }}>
          <Building2 size={32} aria-hidden="true" style={{ margin: "0 auto 1rem", opacity: 0.5 }} />
          <h2>No buildings configured</h2>
          <p>
            {isManager
              ? "Get started by adding your organization's first building."
              : "No physical buildings have been created for this organization yet."}
          </p>
          {isManager && (
            <button
              type="button"
              className="button button-primary"
              onClick={() => setShowAddBuilding(true)}
              style={{ marginTop: "1rem" }}
            >
              Add First Building
            </button>
          )}
        </div>
      )}

      {!loading && buildings.length > 0 && (
        <div className="members-table-wrap">
          <table className="members-table">
            <thead>
              <tr>
                <th>Building Name</th>
                <th>Code</th>
                <th>Address</th>
                <th>Blocks</th>
                <th>Floors</th>
                <th>Rooms</th>
                <th>Status</th>
                <th><span className="sr-only">Actions</span></th>
              </tr>
            </thead>
            <tbody>
              {buildings.map((b) => (
                <tr key={b.id}>
                  <td>
                    <strong>{b.name}</strong>
                  </td>
                  <td>{b.code || "—"}</td>
                  <td>
                    {b.address ? (
                      <span style={{ display: "flex", alignItems: "center", gap: "0.3rem" }}>
                        <MapPin size={13} aria-hidden="true" /> {b.address}
                      </span>
                    ) : (
                      "—"
                    )}
                  </td>
                  <td>{b.block_count}</td>
                  <td>{b.floor_count}</td>
                  <td>{b.room_count}</td>
                  <td>
                    <span className={`members-badge members-badge-${b.is_active ? "active" : "inactive"}`}>
                      {b.is_active ? "active" : "inactive"}
                    </span>
                  </td>
                  <td>
                    <div className="members-actions">
                      <button
                        type="button"
                        className="button button-primary"
                        onClick={() => {
                          setSelectedBuildingId(b.id);
                          navigate(`/app/buildings/${b.id}`);
                        }}
                      >
                        View Structure
                      </button>
                      {isManager && (
                        <button
                          type="button"
                          className="button"
                          onClick={() => void handleToggleActive(b)}
                        >
                          {b.is_active ? "Deactivate" : "Activate"}
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
