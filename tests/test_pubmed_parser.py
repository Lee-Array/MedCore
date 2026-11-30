from medcore.ingestion.pubmed_client import parse_pubmed_xml
from medcore.schemas.pubmed import EvidenceLevel, JournalTier

SAMPLE_XML = """<?xml version="1.0" encoding="UTF-8"?>
<PubmedArticleSet>
  <PubmedArticle>
    <MedlineCitation>
      <PMID>38123456</PMID>
      <Article>
        <Journal>
          <JournalIssue>
            <PubDate><Year>2025</Year><Month>Feb</Month><Day>10</Day></PubDate>
          </JournalIssue>
          <Title>The New England journal of medicine</Title>
          <ISOAbbreviation>N Engl J Med</ISOAbbreviation>
        </Journal>
        <ArticleTitle>Early Norepinephrine in Septic Shock: A Multicenter Randomized Trial.</ArticleTitle>
        <Abstract>
          <AbstractText Label="BACKGROUND">Septic shock carries high mortality.</AbstractText>
          <AbstractText Label="RESULTS">Early norepinephrine improved 28-day survival.</AbstractText>
        </Abstract>
        <AuthorList>
          <Author><LastName>Zhang</LastName><Initials>W</Initials></Author>
          <Author><LastName>Smith</LastName><Initials>JA</Initials></Author>
        </AuthorList>
        <Language>eng</Language>
        <PublicationTypeList>
          <PublicationType>Randomized Controlled Trial</PublicationType>
          <PublicationType>Multicenter Study</PublicationType>
        </PublicationTypeList>
      </Article>
      <MeshHeadingList>
        <MeshHeading><DescriptorName>Shock, Septic</DescriptorName></MeshHeading>
        <MeshHeading><DescriptorName>Norepinephrine</DescriptorName></MeshHeading>
      </MeshHeadingList>
    </MedlineCitation>
    <PubmedData>
      <PublicationStatus>ppublish</PublicationStatus>
      <ArticleIdList>
        <ArticleId IdType="doi">10.1056/NEJMoa2500001</ArticleId>
      </ArticleIdList>
    </PubmedData>
  </PubmedArticle>
  <PubmedArticle>
    <MedlineCitation>
      <PMID>30000001</PMID>
      <Article>
        <Journal>
          <JournalIssue><PubDate><Year>2018</Year></PubDate></JournalIssue>
          <Title>Some Journal</Title>
        </Journal>
        <ArticleTitle>Retracted study on septic shock.</ArticleTitle>
        <Abstract><AbstractText>Faulty data.</AbstractText></Abstract>
        <PublicationTypeList>
          <PublicationType>Retracted Publication</PublicationType>
        </PublicationTypeList>
      </Article>
    </MedlineCitation>
    <PubmedData><PublicationStatus>ppublish</PublicationStatus></PubmedData>
  </PubmedArticle>
</PubmedArticleSet>
"""


def test_parse_pubmed_xml_extracts_metadata_and_retraction() -> None:
    articles = parse_pubmed_xml(SAMPLE_XML)
    assert len(articles) == 2

    rct = articles[0]
    assert rct.pmid == "38123456"
    assert rct.doi == "10.1056/NEJMoa2500001"
    assert rct.pub_year == 2025
    assert rct.evidence_level == EvidenceLevel.RCT
    assert rct.journal_tier == JournalTier.TOP_GENERAL
    assert rct.is_retracted is False
    assert "BACKGROUND: Septic shock carries high mortality." in rct.abstract
    assert "Shock, Septic" in rct.mesh_terms
    assert rct.authors == ["Zhang W", "Smith JA"]

    retracted = articles[1]
    assert retracted.pmid == "30000001"
    assert retracted.is_retracted is True
