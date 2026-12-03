"""
Tests des pages : contrôle d'accès et parcours.

Ce sont les tests de sécurité les plus importants du projet : ils vérifient le
cloisonnement entre organisations (IDOR) et les droits par rôle
(docs/THREAT_MODEL.md, menaces T1, I1, T2, E1, E2).
"""

import uuid

import pytest
from django.urls import reverse

from apps.organizations.models import Role
from tests.factories import MembershipFactory, UserFactory

pytestmark = pytest.mark.django_db


def url(name, org, **kwargs):
    return reverse(f"organizations:{name}", kwargs={"org_id": org.id, **kwargs})


def member_urls(org, target):
    """Toutes les URL de gestion des membres pour une cible donnée."""
    return [
        url("members", org),
        url("member_add", org),
        url("member_deactivate", org, membership_id=target.id),
    ]


class TestAnonymousUser:
    def test_redirection_vers_la_connexion(self, client, org_a):
        org, _ = org_a
        for page in [reverse("organizations:list"), url("home", org), url("members", org)]:
            response = client.get(page)
            assert response.status_code == 302
            assert reverse("account_login") in response["Location"]


class TestOrganizationIsolation:
    """Un membre de B ne doit RIEN pouvoir voir ni faire dans A."""

    def test_la_liste_ne_montre_que_mes_organisations(self, client, org_a, org_b):
        org_a_obj, _ = org_a
        _, members_b = org_b
        client.force_login(members_b[Role.RSSI].user)
        response = client.get(reverse("organizations:list"))
        assert org_a_obj.name not in response.content.decode()

    def test_404_sur_toutes_les_pages_d_une_autre_organisation(self, client, org_a, org_b):
        org_a_obj, members_a = org_a
        _, members_b = org_b
        client.force_login(members_b[Role.RSSI].user)  # RSSI... mais de B
        pages = [url("home", org_a_obj), *member_urls(org_a_obj, members_a[Role.READER])]
        for page in pages:
            assert client.get(page).status_code == 404, page

    def test_impossible_de_modifier_un_membre_d_une_autre_organisation(self, client, org_a, org_b):
        """IDOR : URL de MON organisation + identifiant d'un membre d'une AUTRE organisation."""
        _, members_a = org_a
        org_b_obj, members_b = org_b
        victim = members_a[Role.READER]
        client.force_login(members_b[Role.RSSI].user)

        role_url = url("member_role", org_b_obj, membership_id=victim.id)
        assert client.post(role_url, {"role": Role.RSSI}).status_code == 404
        deactivate_url = url("member_deactivate", org_b_obj, membership_id=victim.id)
        assert client.post(deactivate_url).status_code == 404

        victim.refresh_from_db()
        assert victim.role == Role.READER and victim.is_active

    def test_organisation_inexistante(self, client, org_a):
        _, members = org_a
        client.force_login(members[Role.RSSI].user)
        response = client.get(reverse("organizations:home", kwargs={"org_id": uuid.uuid4()}))
        assert response.status_code == 404

    def test_identifiant_non_uuid_refuse(self, client, org_a):
        _, members = org_a
        client.force_login(members[Role.RSSI].user)
        assert client.get("/org/1/").status_code == 404

    def test_adhesion_desactivee_perd_l_acces(self, client, org_a):
        org, members = org_a
        reader = members[Role.READER]
        reader.is_active = False
        reader.save()
        client.force_login(reader.user)
        assert client.get(url("home", org)).status_code == 404

    def test_organisation_archivee_inaccessible(self, client, org_a):
        org, members = org_a
        org.is_archived = True
        org.save()
        client.force_login(members[Role.READER].user)
        assert client.get(url("home", org)).status_code == 404


class TestRolePermissions:
    @pytest.mark.parametrize("role", Role.values)
    def test_tous_les_membres_voient_l_accueil(self, client, org_a, role):
        org, members = org_a
        client.force_login(members[role].user)
        assert client.get(url("home", org)).status_code == 200

    @pytest.mark.parametrize("role", [Role.RISK_MANAGER, Role.CONTRIBUTOR, Role.READER])
    def test_gestion_des_membres_interdite_hors_rssi(self, client, org_a, role):
        org, members = org_a
        client.force_login(members[role].user)
        for page in member_urls(org, members[Role.READER]):
            assert client.get(page).status_code == 403, page
        # Tentative directe par POST (sans passer par l'interface)
        response = client.post(
            url("member_role", org, membership_id=members[Role.READER].id), {"role": Role.RSSI}
        )
        assert response.status_code == 403
        members[Role.READER].refresh_from_db()
        assert members[Role.READER].role == Role.READER

    def test_le_lien_membres_est_masque_pour_un_lecteur(self, client, org_a):
        org, members = org_a
        client.force_login(members[Role.READER].user)
        assert url("members", org) not in client.get(url("home", org)).content.decode()


class TestMandatoryMfa:
    def test_rssi_sans_mfa_redirige_vers_l_activation(self, client, db):
        rssi = MembershipFactory(role=Role.RSSI)  # pas de TOTP activé
        client.force_login(rssi.user)
        response = client.get(url("home", rssi.organization))
        assert response.status_code == 302
        assert response["Location"] == reverse("mfa_activate_totp")

    def test_lecteur_sans_mfa_autorise(self, client, org_a):
        org, members = org_a
        client.force_login(members[Role.READER].user)
        assert client.get(url("home", org)).status_code == 200


class TestMemberManagement:
    def test_rssi_ajoute_un_membre(self, client, org_a):
        org, members = org_a
        newcomer = UserFactory()
        client.force_login(members[Role.RSSI].user)
        response = client.post(
            url("member_add", org), {"email": newcomer.email, "role": Role.CONTRIBUTOR}
        )
        assert response.status_code == 302
        assert newcomer.memberships.get(organization=org).role == Role.CONTRIBUTOR

    def test_erreur_metier_affichee_et_saisie_conservee(self, client, org_a):
        org, members = org_a
        client.force_login(members[Role.RSSI].user)
        response = client.post(
            url("member_add", org), {"email": "inconnu@exemple.test", "role": Role.READER}
        )
        assert response.status_code == 200
        content = response.content.decode()
        assert "Aucun compte actif" in content
        assert "inconnu@exemple.test" in content  # la saisie n'est pas perdue

    def test_rssi_modifie_un_role(self, client, org_a):
        org, members = org_a
        target = members[Role.READER]
        client.force_login(members[Role.RSSI].user)
        client.post(url("member_role", org, membership_id=target.id), {"role": Role.RISK_MANAGER})
        target.refresh_from_db()
        assert target.role == Role.RISK_MANAGER

    def test_le_changement_de_role_refuse_get(self, client, org_a):
        org, members = org_a
        client.force_login(members[Role.RSSI].user)
        target = members[Role.READER]
        assert client.get(url("member_role", org, membership_id=target.id)).status_code == 405

    def test_retrait_avec_confirmation(self, client, org_a):
        org, members = org_a
        target = members[Role.CONTRIBUTOR]
        client.force_login(members[Role.RSSI].user)
        page = url("member_deactivate", org, membership_id=target.id)
        assert client.get(page).status_code == 200  # page de confirmation, rien n'est fait
        target.refresh_from_db()
        assert target.is_active
        client.post(page)
        target.refresh_from_db()
        assert not target.is_active

    def test_le_rssi_ne_peut_pas_se_retirer_lui_meme(self, client, org_a):
        org, members = org_a
        rssi = members[Role.RSSI]
        client.force_login(rssi.user)
        response = client.post(url("member_deactivate", org, membership_id=rssi.id), follow=True)
        assert "vous retirer vous-même" in response.content.decode()
        rssi.refresh_from_db()
        assert rssi.is_active


class TestHtmxRoleChange:
    """Mise à jour d'une ligne sans rechargement de page (htmx)."""

    HTMX = {"HTTP_HX_REQUEST": "true"}  # en-tête envoyé par htmx

    def test_reponse_partielle_avec_ligne_et_message(self, client, org_a):
        org, members = org_a
        target = members[Role.READER]
        client.force_login(members[Role.RSSI].user)
        response = client.post(
            url("member_role", org, membership_id=target.id),
            {"role": Role.RISK_MANAGER},
            **self.HTMX,
        )
        assert response.status_code == 200
        html = response.content.decode()
        assert "<html" not in html  # fragment, pas une page complète
        assert f'<tr id="member-{target.id}">' in html
        assert f'<option value="{Role.RISK_MANAGER}" selected>' in html
        assert 'hx-swap-oob="innerHTML"' in html
        assert "est désormais « Risk manager »" in html

    def test_erreur_metier_affiche_le_role_reel(self, client, org_a):
        """En cas de refus, la ligne renvoyée montre le rôle réellement enregistré."""
        org, members = org_a
        rssi = members[Role.RSSI]
        client.force_login(rssi.user)
        response = client.post(
            url("member_role", org, membership_id=rssi.id), {"role": Role.READER}, **self.HTMX
        )
        html = response.content.decode()
        assert "Erreur :" in html and "propre rôle" in html
        assert "Responsable (RSSI)" in html
        rssi.refresh_from_db()
        assert rssi.role == Role.RSSI

    def test_sans_javascript_redirection_classique(self, client, org_a):
        org, members = org_a
        client.force_login(members[Role.RSSI].user)
        response = client.post(
            url("member_role", org, membership_id=members[Role.READER].id),
            {"role": Role.CONTRIBUTOR},
        )
        assert response.status_code == 302

    def test_htmx_ne_contourne_pas_les_droits(self, client, org_a):
        org, members = org_a
        client.force_login(members[Role.READER].user)
        response = client.post(
            url("member_role", org, membership_id=members[Role.CONTRIBUTOR].id),
            {"role": Role.RSSI},
            **self.HTMX,
        )
        assert response.status_code == 403

    def test_formulaire_fonctionne_sans_javascript(self, client, org_a):
        """Le formulaire garde action + method : utilisable même si htmx ne se charge pas."""
        org, members = org_a
        client.force_login(members[Role.RSSI].user)
        html = client.get(url("members", org)).content.decode()
        assert 'method="post"' in html and "hx-post=" in html
        assert 'hx-disabled-elt="find button"' in html  # anti double soumission
