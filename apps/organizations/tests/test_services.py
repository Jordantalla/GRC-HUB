"""Tests des règles métier sur les organisations et leurs membres."""

import pytest
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError

from apps.organizations import services
from apps.organizations.models import Membership, Role
from tests.factories import MembershipFactory, UserFactory

pytestmark = pytest.mark.django_db


class TestCreateOrganization:
    def test_le_createur_devient_rssi(self):
        user = UserFactory()
        org = services.create_organization(name="Clinique fictive", first_rssi=user)
        membership = Membership.objects.get(organization=org)
        assert membership.user == user and membership.role == Role.RSSI


class TestAddMember:
    def test_ajout_d_un_compte_existant(self, org_a):
        org, members = org_a
        newcomer = UserFactory()
        m = services.add_member(actor=members[Role.RSSI], email=newcomer.email, role=Role.READER)
        assert m.organization == org and m.role == Role.READER and m.is_active

    def test_recherche_insensible_a_la_casse(self, org_a):
        _, members = org_a
        newcomer = UserFactory(email="frank@exemple.test")
        m = services.add_member(
            actor=members[Role.RSSI], email="  FRANK@Exemple.test ", role=Role.READER
        )
        assert m.user == newcomer

    def test_adresse_inconnue(self, org_a):
        _, members = org_a
        with pytest.raises(services.MembershipError):
            services.add_member(actor=members[Role.RSSI], email="x@inconnu.test", role=Role.READER)

    def test_compte_desactive_refuse(self, org_a):
        _, members = org_a
        inactive = UserFactory(is_active=False)
        with pytest.raises(services.MembershipError):
            services.add_member(actor=members[Role.RSSI], email=inactive.email, role=Role.READER)

    def test_deja_membre(self, org_a):
        _, members = org_a
        existing = members[Role.READER].user
        with pytest.raises(services.MembershipError):
            services.add_member(actor=members[Role.RSSI], email=existing.email, role=Role.READER)

    def test_reactivation_d_un_ancien_membre(self, org_a):
        _, members = org_a
        old = members[Role.READER]
        services.deactivate_member(actor=members[Role.RSSI], target=old)
        m = services.add_member(
            actor=members[Role.RSSI], email=old.user.email, role=Role.CONTRIBUTOR
        )
        assert m.pk == old.pk and m.is_active and m.role == Role.CONTRIBUTOR

    def test_role_invalide(self, org_a):
        _, members = org_a
        with pytest.raises(services.MembershipError):
            services.add_member(actor=members[Role.RSSI], email=UserFactory().email, role="ADMIN")

    @pytest.mark.parametrize("role", [Role.RISK_MANAGER, Role.CONTRIBUTOR, Role.READER])
    def test_seul_le_rssi_peut_ajouter(self, org_a, role):
        _, members = org_a
        with pytest.raises(PermissionDenied):
            services.add_member(actor=members[role], email=UserFactory().email, role=Role.READER)


class TestChangeRole:
    def test_changement_de_role(self, org_a):
        _, members = org_a
        target = members[Role.READER]
        services.change_role(actor=members[Role.RSSI], target=target, new_role=Role.RISK_MANAGER)
        target.refresh_from_db()
        assert target.role == Role.RISK_MANAGER

    def test_impossible_de_modifier_son_propre_role(self, org_a):
        _, members = org_a
        rssi = members[Role.RSSI]
        with pytest.raises(services.MembershipError):
            services.change_role(actor=rssi, target=rssi, new_role=Role.READER)

    def test_un_rssi_peut_en_retrograder_un_autre(self, org_a):
        org, members = org_a
        second_rssi = MembershipFactory(organization=org, role=Role.RSSI)
        services.change_role(actor=second_rssi, target=members[Role.RSSI], new_role=Role.READER)
        members[Role.RSSI].refresh_from_db()
        assert members[Role.RSSI].role == Role.READER

    def test_regle_du_dernier_rssi(self, org_a):
        """
        Avec un seul RSSI actif, la règle bloque son retrait ou sa rétrogradation.
        (Via l'interface, ce cas survient surtout lors d'actions SIMULTANÉES de deux
        RSSI ; on teste donc la règle directement.)
        """
        _, members = org_a
        with pytest.raises(services.MembershipError):
            services._ensure_not_last_rssi(members[Role.RSSI])

    def test_un_rssi_desactive_ne_compte_pas(self, org_a):
        org, members = org_a
        # Un RSSI désactivé ne compte pas : il reste un seul RSSI actif.
        inactive_rssi = MembershipFactory(organization=org, role=Role.RSSI, is_active=False)
        with pytest.raises(services.MembershipError):
            services._ensure_not_last_rssi(members[Role.RSSI])
        assert not inactive_rssi.is_active

    def test_cible_d_une_autre_organisation(self, org_a, org_b):
        _, members_a = org_a
        _, members_b = org_b
        with pytest.raises(PermissionDenied):
            services.change_role(
                actor=members_a[Role.RSSI], target=members_b[Role.READER], new_role=Role.RSSI
            )

    def test_acteur_non_rssi(self, org_a):
        _, members = org_a
        with pytest.raises(PermissionDenied):
            services.change_role(
                actor=members[Role.RISK_MANAGER], target=members[Role.READER], new_role=Role.RSSI
            )

    def test_membre_retire_non_modifiable(self, org_a):
        _, members = org_a
        target = members[Role.READER]
        services.deactivate_member(actor=members[Role.RSSI], target=target)
        with pytest.raises(services.MembershipError):
            services.change_role(actor=members[Role.RSSI], target=target, new_role=Role.RSSI)


class TestDeactivateMember:
    def test_retrait_conserve_l_historique(self, org_a):
        _, members = org_a
        target = members[Role.CONTRIBUTOR]
        services.deactivate_member(actor=members[Role.RSSI], target=target)
        target.refresh_from_db()
        assert target.is_active is False  # désactivé, pas supprimé

    def test_impossible_de_se_retirer_soi_meme(self, org_a):
        _, members = org_a
        rssi = members[Role.RSSI]
        with pytest.raises(services.MembershipError):
            services.deactivate_member(actor=rssi, target=rssi)

    def test_un_rssi_peut_en_retirer_un_autre_s_il_en_reste_un(self, org_a):
        org, members = org_a
        other = MembershipFactory(organization=org, role=Role.RSSI)
        services.deactivate_member(actor=other, target=members[Role.RSSI])
        actifs = Membership.objects.filter(organization=org, role=Role.RSSI, is_active=True)
        assert list(actifs) == [other]

    def test_deja_retire(self, org_a):
        _, members = org_a
        target = members[Role.READER]
        services.deactivate_member(actor=members[Role.RSSI], target=target)
        with pytest.raises(services.MembershipError):
            services.deactivate_member(actor=members[Role.RSSI], target=target)


class TestDatabaseConstraints:
    def test_une_seule_adhesion_par_utilisateur_et_organisation(self, org_a):
        org, members = org_a
        with pytest.raises(IntegrityError):
            Membership.objects.create(
                user=members[Role.READER].user, organization=org, role=Role.RSSI
            )

    def test_role_invalide_refuse_par_la_base(self, org_a):
        org, _ = org_a
        with pytest.raises(IntegrityError):
            Membership.objects.create(user=UserFactory(), organization=org, role="ADMIN")
