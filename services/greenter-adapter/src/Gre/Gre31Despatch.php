<?php

declare(strict_types=1);

namespace Librefact\GreenterAdapter\Gre;

use Greenter\Model\Client\Client;
use Greenter\Model\Despatch\Despatch;

/**
 * Extension of the Greenter Despatch model for GRE Transportista 31.
 *
 * Greenter 5.5 does not model the mandatory sender (remitente), the
 * subcontractor, the freight payer or the optional annotation line. This
 * subclass only adds those attributes; all UBL mapping stays in the adapter
 * builder and its Twig template.
 */
final class Gre31Despatch extends Despatch
{
    /** @var Client|null */
    private $remitente;

    /** @var Client|null */
    private $subcontratador;

    /** @var Client|null */
    private $pagador;

    /** @var string|null */
    private $anotacion;

    public function getRemitente(): ?Client
    {
        return $this->remitente;
    }

    public function setRemitente(?Client $remitente): self
    {
        $this->remitente = $remitente;

        return $this;
    }

    public function getSubcontratador(): ?Client
    {
        return $this->subcontratador;
    }

    public function setSubcontratador(?Client $subcontratador): self
    {
        $this->subcontratador = $subcontratador;

        return $this;
    }

    public function getPagador(): ?Client
    {
        return $this->pagador;
    }

    public function setPagador(?Client $pagador): self
    {
        $this->pagador = $pagador;

        return $this;
    }

    public function getAnotacion(): ?string
    {
        return $this->anotacion;
    }

    public function setAnotacion(?string $anotacion): self
    {
        $this->anotacion = $anotacion;

        return $this;
    }
}
