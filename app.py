from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

DATA = Path(__file__).parent / "data"

st.set_page_config(page_title="Tableau de bord Olist", layout="wide")


def lire(nom, **options):
    return pd.read_csv(DATA / f"{nom}.csv", **options)


@st.cache_data
def charger():
    """Retourne une ligne par article vendu dans une commande livrée."""
    orders = lire(
        "olist_orders_dataset",
        parse_dates=[
            "order_purchase_timestamp",
            "order_delivered_customer_date",
            "order_estimated_delivery_date",
        ],
    )
    orders = orders[orders["order_status"] == "delivered"]

    # Un seul avis par commande (le plus récent) pour éviter les doublons
    avis = (
        lire("olist_order_reviews_dataset")
        .sort_values("review_answer_timestamp")
        .drop_duplicates("order_id", keep="last")[["order_id", "review_score"]]
    )

    produits = lire("olist_products_dataset").merge(
        lire("product_category_name_translation"),
        on="product_category_name",
        how="left",
    )
    produits["categorie"] = (
        produits["product_category_name_english"]
        .fillna(produits["product_category_name"])
        .fillna("inconnue")
    )

    df = (
        lire("olist_order_items_dataset")
        .merge(orders, on="order_id")
        .merge(produits[["product_id", "categorie"]], on="product_id", how="left")
        .merge(lire("olist_customers_dataset"), on="customer_id", how="left")
        .merge(avis, on="order_id", how="left")
    )
    df["mois"] = df["order_purchase_timestamp"].dt.strftime("%Y-%m")
    df["retard"] = (
        df["order_delivered_customer_date"].dt.normalize()
        > df["order_estimated_delivery_date"]
    )
    df["delai"] = (
        df["order_delivered_customer_date"] - df["order_purchase_timestamp"]
    ).dt.days

    # Les mois hors de cette plage sont très incomplets
    return df[df["mois"].between("2017-01", "2018-08")]


def nps(notes):
    notes = notes.dropna()
    if notes.empty:
        return None
    return 100 * ((notes == 5).mean() - (notes <= 3).mean())


df = charger()

st.title("Tableau de bord e-commerce Olist")
st.caption(
    "Commandes livrées, janvier 2017 à août 2018. "
    "CA = prix des articles, hors frais de port."
)

with st.sidebar:
    st.header("Filtres")
    mois = sorted(df["mois"].unique())
    debut, fin = st.select_slider("Période", options=mois, value=(mois[0], mois[-1]))
    etats = st.multiselect("État du client", sorted(df["customer_state"].unique()))
    categories = st.multiselect("Catégorie", sorted(df["categorie"].unique()))

df = df[df["mois"].between(debut, fin)]
if etats:
    df = df[df["customer_state"].isin(etats)]
if categories:
    df = df[df["categorie"].isin(categories)]

if df.empty:
    st.warning("Aucune vente pour ces filtres. Élargis la sélection.")
    st.stop()

commandes = df.drop_duplicates("order_id")
ca = df["price"].sum()
score_nps = nps(commandes["review_score"])

c1, c2, c3, c4 = st.columns(4)
c1.metric("Chiffre d'affaires", f"R$ {ca:,.0f}".replace(",", " "))
c2.metric("Commandes", f"{len(commandes):,}".replace(",", " "))
c3.metric("Panier moyen", f"R$ {ca / len(commandes):.2f}")
c4.metric("NPS approché", "n/d" if score_nps is None else f"{score_nps:.0f}")

ventes, satisfaction, livraison, clients = st.tabs(
    ["Ventes", "Satisfaction", "Livraison", "Clients"]
)

with ventes:
    mensuel = df.groupby("mois", as_index=False)["price"].sum()
    st.plotly_chart(
        px.line(mensuel, x="mois", y="price", markers=True,
                title="Évolution du CA",
                labels={"mois": "Mois", "price": "CA (R$)"}),
        use_container_width=True,
    )
    top = df.groupby("categorie")["price"].sum().nlargest(10).sort_values()
    st.plotly_chart(
        px.bar(top, orientation="h", title="Top 10 des catégories par CA",
               labels={"value": "CA (R$)", "categorie": "Catégorie"}
               ).update_layout(showlegend=False),
        use_container_width=True,
    )

with satisfaction:
    st.caption("NPS approché : note 5 = promoteur, 4 = passif, 1 à 3 = détracteur.")
    par_mois = commandes.groupby("mois")["review_score"].apply(nps).reset_index()
    st.plotly_chart(
        px.line(par_mois, x="mois", y="review_score", markers=True,
                title="Évolution du NPS",
                labels={"mois": "Mois", "review_score": "NPS"}),
        use_container_width=True,
    )
    notes = commandes["review_score"].value_counts().sort_index()
    st.plotly_chart(
        px.bar(notes, title="Répartition des notes",
               labels={"review_score": "Note", "value": "Commandes"}
               ).update_layout(showlegend=False),
        use_container_width=True,
    )

with livraison:
    a, b = st.columns(2)
    a.metric("Délai moyen", f"{commandes['delai'].mean():.1f} jours")
    b.metric("Commandes en retard", f"{commandes['retard'].mean():.1%}")
    effet = commandes.groupby("retard")["review_score"].mean()
    effet.index = effet.index.map({False: "À l'heure", True: "En retard"})
    st.plotly_chart(
        px.bar(effet, title="Note moyenne selon la ponctualité",
               labels={"retard": "Livraison", "value": "Note sur 5"}
               ).update_layout(showlegend=False),
        use_container_width=True,
    )

with clients:
    achats = commandes.groupby("customer_unique_id").size()
    st.metric("Clients ayant commandé plus d'une fois", f"{(achats > 1).mean():.1%}")
    etat = df.groupby("customer_state")["price"].sum().nlargest(10)
    st.plotly_chart(
        px.bar(etat, title="Top 10 des États par CA",
               labels={"customer_state": "État", "value": "CA (R$)"}
               ).update_layout(showlegend=False),
        use_container_width=True,
    )
