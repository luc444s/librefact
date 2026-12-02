<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\Gre;

use Greenter\Model\Despatch\Despatch;
use Greenter\Xml\Builder\DespatchBuilder;
use Librefact\GreenterAdapter\Xml\EmitDocumentXmlSigner;

/**
 * Builds UBL 2.1 for a GRE despatch and applies the adapter certificate.
 */
final class GreDespatchXmlBuilder
{
    /** @var DespatchBuilder */
    private $builder;

    /** @var EmitDocumentXmlSigner */
    private $signer;

    public function __construct(?DespatchBuilder $builder = null, ?EmitDocumentXmlSigner $signer = null)
    {
        $this->builder = $builder ?? new DespatchBuilder();
        $this->signer = $signer ?? new EmitDocumentXmlSigner();
    }

    public function build(Despatch $document): string
    {
        return $this->builder->build($document);
    }

    public function sign(string $unsignedXml, string $certificatePem): string
    {
        return $this->signer->sign($unsignedXml, $certificatePem);
    }
}
