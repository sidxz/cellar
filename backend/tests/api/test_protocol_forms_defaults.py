"""Add default forms: once per category form, idempotent."""


async def test_default_categories_bring_their_forms_and_reseeding_adds_nothing(client):
    r = await client.post("/api/v1/protocol-categories/defaults")
    assert r.status_code in (200, 201), r.text
    forms = (await client.get("/api/v1/protocol-forms")).json()
    enzyme = [f for f in forms if f["name"] in ("IC50 dose-response", "% inhibition single point")]
    assert enzyme and all(f["category_id"] for f in forms)
    again = await client.post("/api/v1/protocol-forms/defaults")
    assert again.status_code == 200, again.text
    assert again.json() == []  # only what it created
    assert len((await client.get("/api/v1/protocol-forms")).json()) == len(forms)


async def test_adding_default_forms_returns_the_ones_it_created(client):
    await client.post("/api/v1/protocol-categories/defaults")
    forms = (await client.get("/api/v1/protocol-forms")).json()
    mbc = next(f for f in forms if f["name"] == "MBC")
    assert (await client.delete(f"/api/v1/protocol-forms/{mbc['id']}")).status_code == 204
    r = await client.post("/api/v1/protocol-forms/defaults")
    assert r.status_code == 200, r.text
    assert [(f["name"], f["category_id"]) for f in r.json()] == [("MBC", mbc["category_id"])]


async def test_thermal_shift_form_comes_with_its_transition_and_keeps_it_on_rename(client):
    await client.post("/api/v1/protocol-categories/defaults")
    forms = (await client.get("/api/v1/protocol-forms")).json()
    thermal = next(f for f in forms if f["name"] == "Thermal shift (ΔTm)")
    want = [
        {
            "window": "Unfolding",
            "channel_key": "ratio",
            "low": 20.0,
            "high": 95.0,
            "measures": ["tm", "delta_tm"],
        }
    ]
    assert (thermal["readout_templates"], thermal["transition_templates"]) == ([], want)
    r = await client.patch(
        f"/api/v1/protocol-forms/{thermal['id']}", json={"name": "Thermal shift (nanoDSF)"}
    )
    assert r.status_code == 200, r.text
    assert r.json()["transition_templates"] == want
