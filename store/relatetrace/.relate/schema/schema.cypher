CREATE CONSTRAINT `blob_key` FOR (n:`ContentBlob`) REQUIRE (n.`hash`) IS KEY;
CREATE CONSTRAINT `claim_key` FOR (n:`Claim`) REQUIRE (n.`run_id`, n.`claim_id`) IS KEY;
CREATE CONSTRAINT `constraint_key` FOR (n:`Constraint`) REQUIRE (n.`run_id`, n.`id`) IS KEY;
CREATE CONSTRAINT `span_key` FOR (n:`Span`) REQUIRE (n.`run_id`, n.`span_id`) IS KEY;
CREATE CONSTRAINT `span_seq` FOR (n:`Span`) REQUIRE (n.`run_id`, n.`seq`) IS UNIQUE;
