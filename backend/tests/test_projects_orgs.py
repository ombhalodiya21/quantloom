from __future__ import annotations

from urllib.parse import parse_qs, urlparse
from uuid import uuid4

from fastapi.testclient import TestClient

from app import main
from app.accounts import router as accounts


def test_projects_files_checklist_org_rbac_and_resource_usage(monkeypatch) -> None:
    links: list[str] = []

    async def capture(_kind: str, _email: str, link: str) -> None:
        links.append(link)

    monkeypatch.setattr(accounts, "_dispatch_link", capture)

    def create_account(client: TestClient, label: str) -> tuple[str, str]:
        email = f"{label}-{uuid4().hex[:10]}@example.com"
        password = "ProjectsStrong!2026"
        assert (
            client.post(
                "/api/auth/signup",
                json={"email": email, "password": password, "full_name": label},
            ).status_code
            == 202
        )
        token = parse_qs(urlparse(links[-1]).query)["token"][0]
        assert client.post("/api/auth/verify-email", json={"token": token}).status_code == 200
        login = client.post("/api/auth/login", json={"email": email, "password": password})
        assert login.status_code == 200
        return email, login.json()["access_token"]

    with TestClient(main.app) as client:
        owner_email, owner_token = create_account(client, "owner")
        owner_headers = {"Authorization": f"Bearer {owner_token}"}
        viewer_email, viewer_token = create_account(client, "viewer")
        viewer_headers = {"Authorization": f"Bearer {viewer_token}"}
        quant_email, quant_token = create_account(client, "quant")
        quant_headers = {"Authorization": f"Bearer {quant_token}"}

        project_response = client.post(
            "/api/projects",
            headers=owner_headers,
            json={
                "name": "Crypto Alpha",
                "description": "Research workspace",
                "market_preset": "CRYPTO",
            },
        )
        assert project_response.status_code == 201
        project = project_response.json()
        project_id = project["id"]
        assert client.get("/api/projects", headers=owner_headers).json()[0]["id"] == project_id
        assert client.get(f"/api/projects/{project_id}", headers=viewer_headers).status_code == 404
        assert client.get("/api/projects", headers=viewer_headers).json() == []
        read_token = client.post(
            "/api/account/tokens",
            headers=owner_headers,
            json={"name": "project reader", "scopes": ["read"]},
        ).json()["token"]
        read_headers = {"Authorization": f"Bearer {read_token}"}
        assert client.get("/api/projects", headers=read_headers).status_code == 200
        assert (
            client.post(
                "/api/projects", headers=read_headers, json={"name": "blocked write"}
            ).status_code
            == 403
        )
        assert (
            client.patch(
                f"/api/projects/{project_id}", headers=owner_headers, json={"name": "Alpha V2"}
            ).json()["name"]
            == "Alpha V2"
        )

        content = "from decimal import Decimal\n\nprint(Decimal('1.25'))\n"
        assert (
            client.put(
                f"/api/projects/{project_id}/files",
                headers=owner_headers,
                json={"path": "strategies/main.py", "content": content},
            ).status_code
            == 200
        )
        clone = client.post(f"/api/projects/{project_id}/clone", headers=owner_headers)
        assert clone.status_code == 201
        cloned_files = client.get(
            f"/api/projects/{clone.json()['id']}/files", headers=owner_headers
        ).json()
        assert cloned_files[0]["path"] == "strategies/main.py"
        assert cloned_files[0]["content"] == content
        assert (
            client.put(
                f"/api/projects/{project_id}/files",
                headers=owner_headers,
                json={"path": "../outside.py", "content": "no"},
            ).status_code
            == 422
        )

        checklist = client.patch(
            "/api/onboarding/checklist",
            headers=owner_headers,
            json={"steps": {"create_project": True, "run_backtest": True}},
        )
        assert checklist.status_code == 200
        assert checklist.json()["steps"]["create_project"] is True
        assert client.get("/api/onboarding/checklist", headers=owner_headers).status_code == 200
        assert (
            client.patch(
                "/api/onboarding/checklist",
                headers=owner_headers,
                json={"steps": {"unknown": True}},
            ).status_code
            == 422
        )

        organization = client.post(
            "/api/orgs", headers=owner_headers, json={"name": "Quant Research"}
        )
        assert organization.status_code == 201
        org_id = organization.json()["id"]
        assert (
            client.post(
                f"/api/orgs/{org_id}/members",
                headers=owner_headers,
                json={"email": viewer_email, "role": "VIEWER"},
            ).status_code
            == 201
        )
        assert (
            client.post(
                f"/api/orgs/{org_id}/members",
                headers=owner_headers,
                json={"email": quant_email, "role": "QUANT"},
            ).status_code
            == 201
        )
        org_project = client.post(
            "/api/projects",
            headers=owner_headers,
            json={"name": "Org strategy", "org_id": org_id},
        )
        assert org_project.status_code == 201
        org_project_id = org_project.json()["id"]
        assert (
            client.get(f"/api/projects/{org_project_id}", headers=viewer_headers).status_code == 200
        )
        assert (
            client.patch(
                f"/api/projects/{org_project_id}",
                headers=viewer_headers,
                json={"description": "forbidden"},
            ).status_code
            == 403
        )
        assert (
            client.put(
                f"/api/projects/{org_project_id}/files",
                headers=viewer_headers,
                json={"path": "main.py", "content": content},
            ).status_code
            == 403
        )
        assert (
            client.delete(f"/api/projects/{org_project_id}", headers=viewer_headers).status_code
            == 403
        )
        assert (
            client.patch(
                f"/api/projects/{org_project_id}",
                headers=quant_headers,
                json={"description": "Quant role can edit"},
            ).status_code
            == 200
        )
        assert client.get(f"/api/orgs/{org_id}/members", headers=viewer_headers).status_code == 200
        assert (
            client.post(
                f"/api/orgs/{org_id}/members",
                headers=viewer_headers,
                json={"email": owner_email, "role": "VIEWER"},
            ).status_code
            == 403
        )

        usage = client.get("/api/resources/usage", headers=owner_headers)
        assert usage.status_code == 200
        assert usage.json()["projects"] >= 2
        assert usage.json()["backtest_runs"] >= 0
        assert "active_workers" in usage.json()
        assert "cache_storage_bytes_estimate" in usage.json()
        assert client.post("/api/resources/cache/cleanup", headers=owner_headers).status_code == 200
        assert (
            client.delete(f"/api/projects/{project_id}", headers=owner_headers).status_code == 200
        )
